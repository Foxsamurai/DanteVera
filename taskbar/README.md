# DanteVera taskbar

The open-app buttons in DanteVera's taskbar, as a Waybar CFFI module (`dv-taskbar.so`): like
Waybar's wlr/taskbar, but when more apps are open than fit, the rest go into a "+N" menu, so the
clock and the right side always stay visible. Built and published as the package
`dantevera-taskbar` by .github/workflows/taskbar.yml.

`waybar_cffi_module.h` is Waybar's module header, copied unchanged from
https://github.com/Alexays/Waybar (MIT licence).
