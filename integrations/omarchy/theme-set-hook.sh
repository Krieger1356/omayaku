#!/usr/bin/env bash
# Omarchy theme-set hook for OmaYaku standalone app.
# Native Omarchy 4 QML plugin updates automatically via qs.Commons.Color;
# this hook immediately notifies any running standalone GTK instance.

pkill -USR1 -f "omayaku/app_gtk.py|bin/omayaku" 2>/dev/null || true
