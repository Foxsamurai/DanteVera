# MouseVera

One mouse and keyboard for two computers on the same network (DanteVera and Windows). Move the
pointer off the edge of the screen and it continues on the other computer.

- **DanteVera:** install MouseVera from the Store, sign out and back in once, then open it from Start.
- **Windows:** download `MouseVera.exe` from the update site (`/mousevera/MouseVera.exe`) and run it.
  When Windows Firewall asks, allow it on **private** networks.

Pair once: click **Pair** next to the other computer, check that both screens show the same code,
and accept on the other one. Then pick which side the other computer stands on.

How it works: it reads the mouse and keyboard directly (Linux: `/dev/input`, Windows: low-level
hooks), so it notices the pointer reaching the edge itself. Input is sent over TLS 1.3 to the
paired computer only (certificates pinned at pairing). Ports: 24860/tcp (link), 24861/udp
(finding each other), settings page on 127.0.0.1:24862.

Pure Go standard library, no dependencies. `go test -race ./...` runs a full crossing between two
pretend computers over a real encrypted connection.
