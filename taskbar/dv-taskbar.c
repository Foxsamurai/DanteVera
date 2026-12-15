/* DanteVera's taskbar: the open-app buttons in Waybar, like wlr/taskbar, but when there are more
 * apps than fit, the rest go into a "+N" menu (it opens upwards on a bottom taskbar), so the clock
 * and everything on the right always stay visible.
 *
 * A Waybar CFFI module. Talks to Hyprland directly (its socket), so it knows each window's address,
 * workspace and screen.
 *   click            focus the app (or bring it back if minimized); click the active app = minimize
 *   middle click     close it
 * Config (Waybar's "cffi/taskbar" block): module_path, icon-size, ignore-list (window classes the
 * pinned apps already show), app_ids-mapping, position ("top"/"bottom").
 */
#include <gio/gdesktopappinfo.h>
#include <gio/gio.h>
#include <gtk/gtk.h>
#include <json-glib/json-glib.h>
#include <stdlib.h>
#include <string.h>

#include "waybar_cffi_module.h"

/* Version 1: what Debian 13's Waybar (0.12) accepts; newer Waybars accept it too. In it, text
 * settings arrive bare ("bottom") and everything else as JSON. */
const size_t wbcffi_version = 1;

typedef struct {
    char *addr, *cls, *title, *icon;
    gboolean minimized, active;
} Win;

typedef struct {
    GtkWidget *root;      /* waybar's container for us */
    GtkWidget *box;       /* named "taskbar", so the theme's "#taskbar button" styling applies */
    GtkWidget *more;      /* the "+N" button */
    GPtrArray *overflow;  /* addresses in the "+N" menu */
    int icon_size;
    gboolean bottom;
    GHashTable *ignore;   /* class -> 1 */
    GHashTable *mapping;  /* class -> desktop id */
    GHashTable *icons;    /* class -> icon name (cache) */
    GPtrArray *order;     /* addresses in the order they appeared */
    GPtrArray *wins;      /* Win*, current, in order */
    int capacity, last_capacity;
    guint pending;        /* debounce timer */
    GSocketConnection *events;
    GDataInputStream *events_in;
    GCancellable *cancel;
    gboolean dead;
} Bar;

/* ---------------------------------------------------------------- Hyprland */
static char *hypr_path(const char *sock) {
    const char *rt = g_getenv("XDG_RUNTIME_DIR"), *sig = g_getenv("HYPRLAND_INSTANCE_SIGNATURE");
    if (!rt || !sig) return NULL;
    return g_strdup_printf("%s/hypr/%s/%s", rt, sig, sock);
}

static char *hypr(const char *cmd) {
    char *path = hypr_path(".socket.sock");
    if (!path) return NULL;
    GSocketClient *cl = g_socket_client_new();
    g_socket_client_set_timeout(cl, 2);
    GSocketAddress *a = g_unix_socket_address_new(path);
    GSocketConnection *c = g_socket_client_connect(cl, G_SOCKET_CONNECTABLE(a), NULL, NULL);
    g_object_unref(a);
    g_object_unref(cl);
    g_free(path);
    if (!c) return NULL;
    GOutputStream *out = g_io_stream_get_output_stream(G_IO_STREAM(c));
    g_output_stream_write_all(out, cmd, strlen(cmd), NULL, NULL, NULL);
    GInputStream *in = g_io_stream_get_input_stream(G_IO_STREAM(c));
    GString *s = g_string_new(NULL);
    char buf[8192];
    gssize n;
    while ((n = g_input_stream_read(in, buf, sizeof buf, NULL, NULL)) > 0) g_string_append_len(s, buf, n);
    g_object_unref(c);
    return g_string_free(s, FALSE);
}

static void hypr_dispatch(const char *fmt, const char *addr) {
    char *cmd = g_strdup_printf(fmt, addr);
    g_free(hypr(cmd));
    g_free(cmd);
}

static void run(const char *a, const char *b, const char *c) {
    const char *argv[] = {a, b, c, NULL};
    g_spawn_async(NULL, (char **)argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, NULL);
}

/* ---------------------------------------------------------------- icons */
static char *icon_for(Bar *b, const char *cls) {
    char *cached = g_hash_table_lookup(b->icons, cls);
    if (cached) return cached;
    char *icon = NULL;
    const char *mapped = g_hash_table_lookup(b->mapping, cls);
    char *lower = g_ascii_strdown(cls, -1);
    const char *tries[] = {mapped, cls, lower, NULL};
    for (int i = 0; i < 3; i++) {
        if (!tries[i]) continue;
        char *id = g_strconcat(tries[i], ".desktop", NULL);
        GDesktopAppInfo *ai = g_desktop_app_info_new(id);
        g_free(id);
        if (ai) {
            GIcon *gi = g_app_info_get_icon(G_APP_INFO(ai));
            if (gi) icon = g_icon_to_string(gi);
            g_object_unref(ai);
            if (icon) break;
        }
    }
    if (!icon) { /* an app whose window class matches StartupWMClass */
        GList *all = g_app_info_get_all();
        for (GList *l = all; l && !icon; l = l->next) {
            if (!G_IS_DESKTOP_APP_INFO(l->data)) continue;
            const char *wm = g_desktop_app_info_get_startup_wm_class(l->data);
            if (wm && g_ascii_strcasecmp(wm, cls) == 0) {
                GIcon *gi = g_app_info_get_icon(l->data);
                if (gi) icon = g_icon_to_string(gi);
            }
        }
        g_list_free_full(all, g_object_unref);
    }
    if (!icon && gtk_icon_theme_has_icon(gtk_icon_theme_get_default(), lower)) icon = g_strdup(lower);
    if (!icon) icon = g_strdup("application-x-executable");
    g_free(lower);
    g_hash_table_insert(b->icons, g_strdup(cls), icon);
    return icon;
}

static GtkWidget *icon_widget(const char *icon, int size) {
    GIcon *gi = g_icon_new_for_string(icon, NULL);
    GtkWidget *img;
    if (gi) {
        img = gtk_image_new_from_gicon(gi, GTK_ICON_SIZE_BUTTON);
        g_object_unref(gi);
    } else {
        img = gtk_image_new_from_icon_name("application-x-executable", GTK_ICON_SIZE_BUTTON);
    }
    gtk_image_set_pixel_size(GTK_IMAGE(img), size);
    return img;
}

/* ---------------------------------------------------------------- reading the windows */
static void win_free(gpointer p) {
    Win *w = p;
    g_free(w->addr); g_free(w->cls); g_free(w->title); g_free(w->icon);
    g_free(w);
}

/* Which Hyprland monitor id is this bar on? (matched by position) */
static int my_monitor(Bar *b) {
    GdkWindow *gw = gtk_widget_get_window(b->root);
    if (!gw) return -1;
    GdkMonitor *m = gdk_display_get_monitor_at_window(gdk_window_get_display(gw), gw);
    if (!m) return -1;
    GdkRectangle g;
    gdk_monitor_get_geometry(m, &g);
    char *js = hypr("j/monitors");
    int id = -1;
    if (js) {
        JsonParser *p = json_parser_new();
        if (json_parser_load_from_data(p, js, -1, NULL) && JSON_NODE_HOLDS_ARRAY(json_parser_get_root(p))) {
            JsonArray *arr = json_node_get_array(json_parser_get_root(p));
            for (guint i = 0; i < json_array_get_length(arr); i++) {
                JsonObject *o = json_array_get_object_element(arr, i);
                if (json_object_get_int_member_with_default(o, "x", -99999) == g.x &&
                    json_object_get_int_member_with_default(o, "y", -99999) == g.y) {
                    id = json_object_get_int_member_with_default(o, "id", -1);
                    break;
                }
            }
        }
        g_object_unref(p);
        g_free(js);
    }
    return id;
}

static void read_windows(Bar *b) {
    g_ptr_array_set_size(b->wins, 0);
    char *active = NULL, *js = hypr("j/activewindow");
    if (js) {
        JsonParser *p = json_parser_new();
        if (json_parser_load_from_data(p, js, -1, NULL) && JSON_NODE_HOLDS_OBJECT(json_parser_get_root(p)))
            active = g_strdup(json_object_get_string_member_with_default(
                json_node_get_object(json_parser_get_root(p)), "address", ""));
        g_object_unref(p);
        g_free(js);
    }
    int mon = my_monitor(b);
    js = hypr("j/clients");
    if (!js) { g_free(active); return; }
    JsonParser *p = json_parser_new();
    if (json_parser_load_from_data(p, js, -1, NULL) && JSON_NODE_HOLDS_ARRAY(json_parser_get_root(p))) {
        JsonArray *arr = json_node_get_array(json_parser_get_root(p));
        GHashTable *byaddr = g_hash_table_new_full(g_str_hash, g_str_equal, NULL, win_free);
        for (guint i = 0; i < json_array_get_length(arr); i++) {
            JsonObject *o = json_array_get_object_element(arr, i);
            const char *addr = json_object_get_string_member_with_default(o, "address", "");
            const char *cls = json_object_get_string_member_with_default(o, "class", "");
            if (!*addr || !json_object_get_boolean_member_with_default(o, "mapped", TRUE)) continue;
            if (!*cls || g_hash_table_contains(b->ignore, cls)) continue;
            JsonObject *ws = json_object_get_object_member(o, "workspace");
            const char *wsname = ws ? json_object_get_string_member_with_default(ws, "name", "") : "";
            gint64 wsid = ws ? json_object_get_int_member_with_default(ws, "id", 1) : 1;
            gboolean minimized = g_strcmp0(wsname, "special:minimized") == 0;
            if (wsid < 0 && !minimized) continue;  /* other hidden scratch areas */
            if (mon >= 0 && !minimized && json_object_get_int_member_with_default(o, "monitor", mon) != mon) continue;
            Win *w = g_new0(Win, 1);
            w->addr = g_strdup(addr);
            w->cls = g_strdup(cls);
            w->title = g_strdup(json_object_get_string_member_with_default(o, "title", cls));
            w->icon = g_strdup(icon_for(b, cls));
            w->minimized = minimized;
            w->active = active && g_strcmp0(active, addr) == 0;
            g_hash_table_insert(byaddr, w->addr, w);
        }
        /* Keep the order apps appeared in; new ones go at the end. */
        GPtrArray *order = g_ptr_array_new_with_free_func(g_free);
        for (guint i = 0; i < b->order->len; i++) {
            const char *a = g_ptr_array_index(b->order, i);
            if (g_hash_table_contains(byaddr, a)) g_ptr_array_add(order, g_strdup(a));
        }
        for (guint i = 0; i < json_array_get_length(arr); i++) {
            const char *a = json_object_get_string_member_with_default(json_array_get_object_element(arr, i), "address", "");
            gboolean known = FALSE;
            for (guint j = 0; j < order->len && !known; j++) known = !g_strcmp0(g_ptr_array_index(order, j), a);
            if (!known && g_hash_table_contains(byaddr, a)) g_ptr_array_add(order, g_strdup(a));
        }
        g_ptr_array_unref(b->order);
        b->order = order;
        for (guint i = 0; i < order->len; i++) {
            Win *w = g_hash_table_lookup(byaddr, g_ptr_array_index(order, i));
            g_hash_table_steal(byaddr, w->addr);
            g_ptr_array_add(b->wins, w);
        }
        g_hash_table_unref(byaddr);
    }
    g_object_unref(p);
    g_free(js);
    g_free(active);
}

/* ---------------------------------------------------------------- actions */
static void activate(Win *w) {
    if (w->minimized) run("dantevera-wm", "restore", w->addr);
    else if (w->active) run("dantevera-wm", "minimize", NULL);
    else hypr_dispatch("dispatch focuswindow address:%s", w->addr);
}

static Win *win_of(Bar *b, GtkWidget *btn) {
    const char *addr = g_object_get_data(G_OBJECT(btn), "addr");
    for (guint i = 0; i < b->wins->len; i++) {
        Win *w = g_ptr_array_index(b->wins, i);
        if (!g_strcmp0(w->addr, addr)) return w;
    }
    return NULL;
}

static gboolean on_press(GtkWidget *btn, GdkEventButton *ev, Bar *b) {
    if (ev->type != GDK_BUTTON_RELEASE) return FALSE;
    Win *w = win_of(b, btn);
    if (!w) return FALSE;
    if (ev->button == 2) hypr_dispatch("dispatch closewindow address:%s", w->addr);
    else if (ev->button == 1) activate(w);
    else return FALSE;
    if (GTK_IS_MENU_ITEM(btn)) gtk_menu_shell_deactivate(GTK_MENU_SHELL(gtk_widget_get_parent(btn)));
    return TRUE;
}

/* ---------------------------------------------------------------- drawing */
/* The "+N" menu: a real pop-up (like the tray's menus), so it can reach past the thin bar. */
static void on_more(GtkWidget *btn, Bar *b) {
    GtkWidget *menu = gtk_menu_new();
    gtk_style_context_add_class(gtk_widget_get_style_context(menu), "taskbar-more");
    for (guint i = 0; i < b->overflow->len; i++) {
        Win *w = NULL;
        for (guint j = 0; j < b->wins->len && !w; j++) {
            Win *x = g_ptr_array_index(b->wins, j);
            if (!g_strcmp0(x->addr, g_ptr_array_index(b->overflow, i))) w = x;
        }
        if (!w) continue;
        GtkWidget *item = gtk_menu_item_new();
        GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
        gtk_box_pack_start(GTK_BOX(row), icon_widget(w->icon, b->icon_size), FALSE, FALSE, 0);
        char *t = w->minimized ? g_strconcat(w->title, "  (minimized)", NULL) : g_strdup(w->title);
        GtkWidget *l = gtk_label_new(t);
        g_free(t);
        gtk_label_set_ellipsize(GTK_LABEL(l), PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(l), 48);
        gtk_label_set_xalign(GTK_LABEL(l), 0);
        gtk_box_pack_start(GTK_BOX(row), l, TRUE, TRUE, 0);
        gtk_container_add(GTK_CONTAINER(item), row);
        gtk_widget_set_tooltip_text(item, "Click to open, middle-click to close");
        g_object_set_data_full(G_OBJECT(item), "addr", g_strdup(w->addr), g_free);
        g_signal_connect(item, "button-release-event", G_CALLBACK(on_press), b);
        gtk_menu_shell_append(GTK_MENU_SHELL(menu), item);
    }
    gtk_widget_show_all(menu);
    g_signal_connect(menu, "deactivate", G_CALLBACK(gtk_widget_destroy), NULL);
    gtk_menu_popup_at_widget(GTK_MENU(menu), btn,
                             b->bottom ? GDK_GRAVITY_NORTH_WEST : GDK_GRAVITY_SOUTH_WEST,
                             b->bottom ? GDK_GRAVITY_SOUTH_WEST : GDK_GRAVITY_NORTH_WEST, NULL);
}

static void clear(GtkWidget *box) {
    GList *kids = gtk_container_get_children(GTK_CONTAINER(box));
    for (GList *l = kids; l; l = l->next) gtk_widget_destroy(l->data);
    g_list_free(kids);
}

static GtkWidget *app_button(Bar *b, Win *w) {
    GtkWidget *btn = gtk_button_new();
    gtk_button_set_relief(GTK_BUTTON(btn), GTK_RELIEF_NONE);
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_box_pack_start(GTK_BOX(row), icon_widget(w->icon, b->icon_size), FALSE, FALSE, 0);
    gtk_container_add(GTK_CONTAINER(btn), row);
    gtk_widget_set_tooltip_text(btn, w->title);
    GtkStyleContext *sc = gtk_widget_get_style_context(btn);
    if (w->active) gtk_style_context_add_class(sc, "active");
    if (w->minimized) gtk_style_context_add_class(sc, "minimized");
    g_object_set_data_full(G_OBJECT(btn), "addr", g_strdup(w->addr), g_free);
    g_signal_connect(btn, "button-release-event", G_CALLBACK(on_press), b);
    return btn;
}

/* How many buttons fit: the bar's width minus everything else in it. */
static int natural(GtkWidget *w) {
    if (!gtk_widget_get_visible(w)) return 0;
    int min = 0, nat = 0;
    gtk_widget_get_preferred_width(w, &min, &nat);
    return nat;
}

static int fit(Bar *b) {
    GtkWidget *top = gtk_widget_get_toplevel(b->root);
    int width = gtk_widget_get_allocated_width(top);
    if (width <= 1) return 1000;
    int others = 0;
    /* walk up from our container: add every sibling at each level */
    GtkWidget *child = b->root;
    for (GtkWidget *parent = gtk_widget_get_parent(child); parent && parent != top;
         child = parent, parent = gtk_widget_get_parent(parent)) {
        if (!GTK_IS_BOX(parent)) continue;
        GList *kids = gtk_container_get_children(GTK_CONTAINER(parent));
        for (GList *l = kids; l; l = l->next)
            if (l->data != child) others += natural(l->data);
        g_list_free(kids);
    }
    int btn = b->icon_size + 22;  /* icon + the theme's padding and margins */
    if (b->wins->len) {
        GList *kids = gtk_container_get_children(GTK_CONTAINER(b->box));
        if (kids && kids->data != b->more) { int n = natural(kids->data); if (n > 0) btn = n; }
        g_list_free(kids);
    }
    int room = width - others - 16;
    int n = room / MAX(btn, 1);
    if (n < (int)b->wins->len) n = (room - (btn + 18)) / MAX(btn, 1);  /* leave room for "+N" */
    return MAX(n, 1);
}

static void draw(Bar *b) {
    clear(b->box);
    g_ptr_array_set_size(b->overflow, 0);
    int cap = b->capacity;
    guint n = b->wins->len;
    guint shown = n <= (guint)cap ? n : (guint)cap;
    /* The app you're using always stays on the taskbar: swap it into the last visible spot. */
    int active_at = -1;
    for (guint i = 0; i < n; i++) if (((Win *)g_ptr_array_index(b->wins, i))->active) active_at = i;
    for (guint i = 0; i < n; i++) {
        guint at = i;
        if (shown < n && active_at >= (int)shown) {
            if (i == shown - 1) at = active_at;
            else if ((int)i == active_at) at = shown - 1;
        }
        Win *w = g_ptr_array_index(b->wins, at);
        if (i < shown) gtk_box_pack_start(GTK_BOX(b->box), app_button(b, w), FALSE, FALSE, 0);
        else g_ptr_array_add(b->overflow, g_strdup(w->addr));
    }
    if (shown < n) {
        char *label = g_strdup_printf("%s +%u", b->bottom ? "▴" : "▾", n - shown);
        b->more = gtk_button_new_with_label(label);
        gtk_button_set_relief(GTK_BUTTON(b->more), GTK_RELIEF_NONE);
        g_signal_connect(b->more, "clicked", G_CALLBACK(on_more), b);
        gtk_widget_set_tooltip_text(b->more, "More open apps");
        gtk_style_context_add_class(gtk_widget_get_style_context(b->more), "more");
        gtk_box_pack_start(GTK_BOX(b->box), b->more, FALSE, FALSE, 0);
        g_free(label);
    } else {
        b->more = NULL;
    }
    gtk_widget_show_all(b->box);
}

static void refresh_now(Bar *b) {
    read_windows(b);
    b->capacity = 1000;
    draw(b);        /* everything, so the buttons' real width can be measured */
    b->capacity = fit(b);
    if (b->capacity < (int)b->wins->len) draw(b);
    b->last_capacity = b->capacity;
}

static gboolean refresh_cb(gpointer p) {
    Bar *b = p;
    b->pending = 0;
    if (!b->dead) refresh_now(b);
    return G_SOURCE_REMOVE;
}

static void schedule(Bar *b, guint ms) {
    if (b->pending) g_source_remove(b->pending);
    b->pending = g_timeout_add(ms, refresh_cb, b);
}

/* The bar changed size (a screen turned, the clock got wider): see if the count still fits. */
static void on_alloc(GtkWidget *w, GdkRectangle *r, Bar *b) {
    (void)w; (void)r;
    if (!b->pending && b->wins->len && fit(b) != b->last_capacity) schedule(b, 50);
}

/* ---------------------------------------------------------------- Hyprland's event stream */
static void listen_events(Bar *b);
static gboolean retry_listen(gpointer b) { listen_events(b); return G_SOURCE_REMOVE; }

static void on_line(GObject *src, GAsyncResult *res, gpointer p) {
    Bar *b = p;
    gsize len = 0;
    GError *err = NULL;
    char *line = g_data_input_stream_read_line_finish(G_DATA_INPUT_STREAM(src), res, &len, &err);
    if (!line) {
        if (err && g_error_matches(err, G_IO_ERROR, G_IO_ERROR_CANCELLED)) { g_error_free(err); return; }
        g_clear_error(&err);
        g_clear_object(&b->events_in);
        g_clear_object(&b->events);
        g_timeout_add_seconds(2, retry_listen, b);  /* Hyprland restarted */
        return;
    }
    static const char *ev[] = {"openwindow>>", "closewindow>>", "movewindow", "windowtitle", "activewindowv2>>",
                               "workspace>>", "focusedmon>>", "monitoradded", "monitorremoved", "minimized>>",
                               "changefloatingmode>>", "activespecial>>", NULL};
    for (int i = 0; ev[i]; i++)
        if (g_str_has_prefix(line, ev[i])) { schedule(b, g_str_has_prefix(line, "windowtitle") ? 400 : 60); break; }
    g_free(line);
    g_data_input_stream_read_line_async(b->events_in, G_PRIORITY_DEFAULT, b->cancel, on_line, b);
}

static void listen_events(Bar *b) {
    if (b->dead || b->events) return;
    char *path = hypr_path(".socket2.sock");
    if (!path) return;
    GSocketClient *cl = g_socket_client_new();
    GSocketAddress *a = g_unix_socket_address_new(path);
    b->events = g_socket_client_connect(cl, G_SOCKET_CONNECTABLE(a), NULL, NULL);
    g_object_unref(a);
    g_object_unref(cl);
    g_free(path);
    if (!b->events) { g_timeout_add_seconds(2, retry_listen, b); return; }
    b->events_in = g_data_input_stream_new(g_io_stream_get_input_stream(G_IO_STREAM(b->events)));
    g_data_input_stream_read_line_async(b->events_in, G_PRIORITY_DEFAULT, b->cancel, on_line, b);
    schedule(b, 10);
}

/* ---------------------------------------------------------------- config */
static JsonNode *parse(const char *s) {
    JsonParser *p = json_parser_new();
    JsonNode *n = NULL;
    if (s && json_parser_load_from_data(p, s, -1, NULL) && json_parser_get_root(p))
        n = json_node_copy(json_parser_get_root(p));
    g_object_unref(p);
    if (!n && s) {  /* a bare text setting */
        n = json_node_new(JSON_NODE_VALUE);
        json_node_set_string(n, s);
    }
    return n;
}

static void configure(Bar *b, const wbcffi_config_entry *e, size_t n) {
    for (size_t i = 0; i < n; i++) {
        JsonNode *v = parse(e[i].value);
        if (!v) continue;
        if (!strcmp(e[i].key, "icon-size") && JSON_NODE_HOLDS_VALUE(v)) b->icon_size = json_node_get_int(v);
        else if (!strcmp(e[i].key, "position") && JSON_NODE_HOLDS_VALUE(v))
            b->bottom = !g_strcmp0(json_node_get_string(v), "bottom");
        else if (!strcmp(e[i].key, "ignore-list") && JSON_NODE_HOLDS_ARRAY(v)) {
            JsonArray *a = json_node_get_array(v);
            for (guint j = 0; j < json_array_get_length(a); j++)
                g_hash_table_add(b->ignore, g_strdup(json_array_get_string_element(a, j)));
        } else if (!strcmp(e[i].key, "app_ids-mapping") && JSON_NODE_HOLDS_OBJECT(v)) {
            JsonObject *o = json_node_get_object(v);
            GList *keys = json_object_get_members(o);
            for (GList *k = keys; k; k = k->next)
                g_hash_table_insert(b->mapping, g_strdup(k->data), g_strdup(json_object_get_string_member(o, k->data)));
            g_list_free(keys);
        }
        json_node_unref(v);
    }
    if (b->icon_size < 8 || b->icon_size > 128) b->icon_size = 22;
}

/* ---------------------------------------------------------------- Waybar's entry points */
void *wbcffi_init(const wbcffi_init_info *info, const wbcffi_config_entry *config, size_t len) {
    Bar *b = g_new0(Bar, 1);
    b->icon_size = 22;
    b->ignore = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    b->mapping = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
    b->icons = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
    b->order = g_ptr_array_new_with_free_func(g_free);
    b->wins = g_ptr_array_new_with_free_func(win_free);
    b->cancel = g_cancellable_new();
    configure(b, config, len);
    b->root = GTK_WIDGET(info->get_root_widget(info->obj));
    b->box = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_widget_set_name(b->box, "taskbar");
    gtk_container_add(GTK_CONTAINER(b->root), b->box);
    b->overflow = g_ptr_array_new_with_free_func(g_free);
    gtk_widget_show_all(b->root);
    g_signal_connect_after(gtk_widget_get_toplevel(b->root), "size-allocate", G_CALLBACK(on_alloc), b);
    listen_events(b);
    schedule(b, 300);
    return b;
}

void wbcffi_deinit(void *p) {
    Bar *b = p;
    b->dead = TRUE;
    if (b->pending) g_source_remove(b->pending);
    g_cancellable_cancel(b->cancel);
    g_clear_object(&b->events_in);
    g_clear_object(&b->events);
    /* the rest is freed with the process; Waybar only deinits on exit or reload */
}

void wbcffi_refresh(void *p, int signal) { (void)signal; schedule(p, 10); }
