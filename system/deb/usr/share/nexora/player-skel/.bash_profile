# NEXORA: start the console interface on tty1 (autologin).
if [ -z "${DISPLAY:-}" ] && [ "$(tty)" = "/dev/tty1" ]; then
    exec startx -- -nolisten tcp -keeptty vt1 >"$HOME/.cache/xorg-session.log" 2>&1
fi
