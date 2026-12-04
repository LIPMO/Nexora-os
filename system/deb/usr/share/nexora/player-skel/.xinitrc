#!/bin/sh
# NEXORA graphical session.
xset s off -dpms s noblank 2>/dev/null
[ -x /usr/bin/setxkbmap ] && setxkbmap -layout "$(. /etc/default/keyboard 2>/dev/null; echo "${XKBLAYOUT:-fr}")" 2>/dev/null
exec openbox-session
