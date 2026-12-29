# 1. A fence, not only settings

29 December 2026. Accepted.

**Situation.** The programs under test are the real ones. By default they write into the owner's idea box, notes and queues, and talk to the live services. Every one has settings for that, but a forgotten one, or a new default in tomorrow's version, would put invented ideas into the owner's real box, or stop a real queue.

**Choice.** Each program is started through `fence`, which uses Landlock, a part of the Linux kernel that needs no special rights. The program and everything it starts can write only into the folder of this test, read only the system, its own code and the models, and connect only to the ports of this test. If the kernel cannot do this, nothing is started.

**Rejected.**
- Only settings and a HOME of its own: right today, silent when it is wrong tomorrow. Both are still set; the fence is what makes a mistake loud.
- bubblewrap: user namespaces are switched off for it on this machine.
- Docker: the programs would need images and other paths, so it would not be the same installation that the owner runs.

**Price.** Linux 6.12 or newer. UDP and Unix sockets with a path are not covered; the address of the systemd user bus is taken out of the environment instead.
