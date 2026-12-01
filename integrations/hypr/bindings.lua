-- >>> omayaku >>>
-- OmaYaku English <-> Japanese translator bindings for Omarchy 4 (bindings.lua)
-- Stock Omarchy binds SUPER + J to togglesplit; SUPER + SHIFT + J is unbound by default.
-- Uses omayaku-toggle, which prefers the native omarchy-shell overlay and falls back to standalone GTK.
o.bind("SUPER + SHIFT + J", "OmaYaku Translator (EN <-> JA)", "omayaku-toggle")
o.bind("SUPER + SHIFT + ALT + J", "OmaYaku Translate Selection", "omayaku-toggle --selection")
-- <<< omayaku <<<
