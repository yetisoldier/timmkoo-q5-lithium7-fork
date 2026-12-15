#!/system/bin/sh
# Q5 Wi-Fi rejoin helper (m7 / v1.0.4). Repairs the daemon-side "disabled" drift
# left by the framework's select-network side effect (WifiConfigStore
# .selectNetwork -> markAllNetworksDisabledExcept plus supplicant SELECT_NETWORK
# semantics) and issues one bounded, gated RECONNECT while disconnected.
#
# Contract (.specs/bob-m7-wifi-reconnect-spec.md §3, invariants V1..V5):
#  - acts only while wpa_state=DISCONNECTED;
#  - re-enables ONLY daemon networks flagged [DISABLED] whose framework
#    NetworkSelectionStatus is NETWORK_SELECTION_ENABLED; never [TEMP-DISABLED];
#  - never issues save_config/select_network/set_network/disable_network/
#    remove_network; never touches STA_AUTOCONNECT; never holds a wakelock;
#  - at most 1 reconnect per 60 s, 3 per rolling 240 s, plus 600 s backoff after
#    3 consecutive orders that did not reach COMPLETED.
set -eu

iface=wlan0
off_file=/data/misc/wifi/q5-wifi-rejoin.off
state_file=/data/misc/wifi/q5-wifi-rejoin.state
tick=20
min_gap=60
win=240
win_max=3
backoff=600
defer=75

say() { log -p i -t Q5WiFi "rejoin: $*"; }

active() {
    [ "$(getprop init.svc.p2p_supplicant)" = running ] ||
        [ "$(getprop init.svc.wpa_supplicant)" = running ]
}

supplicant_state() {
    wpa_cli -i "$iface" status 2>/dev/null | grep -m1 '^wpa_state=' | cut -d= -f2-
}

# Rolling-window accounting on wall clock (survives suspend correctly).
win_prune() {
    cutoff=$(( $(date +%s) - win ))
    [ -f "$state_file" ] || return 1
    tmp="$state_file.$$"
    while read -r t; do
        case "$t" in ''|*[!0-9]*) continue;; esac
        [ "$t" -gt "$cutoff" ] && printf '%s\n' "$t"
    done < "$state_file" > "$tmp" || true
    mv "$tmp" "$state_file"
}

win_count() {
    win_prune || { echo 0; return; }
    wc -l < "$state_file" | tr -d ' '
}

order_recorded() { printf '%s\n' "$(date +%s)" >> "$state_file" 2>/dev/null || true; }

# framework_enabled <id>: 0 iff the latest dumpsys snapshot shows this id with
# NetworkSelectionStatus NETWORK_SELECTION_ENABLED. Pure shell: awk is not a
# dependency we may assume on this vendor /system. Fails closed (1).
framework_enabled() {
    [ -n "$wcfg" ] || return 1
    printf '%s\n' "$wcfg" | while read -r line; do
        case "$line" in
        *"ID: "*" SSID: "*)
            idrest=${line#*ID: }
            cur=${idrest%% *}
            ;;
        *"NetworkSelectionStatus NETWORK_SELECTION_"*)
            sel=${line##*NETWORK_SELECTION_}
            if [ "$cur" = "$1" ] && [ "$sel" = "ENABLED" ]; then
                echo yes
                break
            fi
            cur=
            ;;
        esac
    done | grep -q yes
}

eligible_enabled_ids() {
    while IFS="$(printf '\t')" read -r id ssid bssid flags; do
        case "$id" in ''|*[!0-9]*) continue;; esac
        case "$flags" in *DISABLED*) continue;; esac
        auth=$(wpa_cli -i "$iface" get_network "$id" key_mgmt 2>/dev/null) || continue
        case "$auth" in *EAP*|*IEEE8021X*|*WPS*) continue;; esac
        printf '%s ' "$id"
    done <<EOF
$1
EOF
}

# in_range <ids> <list_networks>: 0 iff an eligible id is plausibly in range.
# A hidden network (scan_ssid=1) is always eligible. A completely empty BSS
# cache cannot disambiguate and is treated as in range (the supplicant scans
# ~every 15 s anyway; a bound on orders in §3.2.6 still applies). A populated
# cache without the SSID is strong evidence of out of range.
in_range() {
    bss=$(wpa_cli -i "$iface" scan_results 2>/dev/null) || bss=
    [ -n "$bss" ] || return 0
    while IFS="$(printf '\t')" read -r id ssid bssid flags; do
        case "$id" in ''|*[!0-9]*) continue;; esac
        case " $1 " in *" $id "*) :;; *) continue;; esac
        hid=$(wpa_cli -i "$iface" get_network "$id" scan_ssid 2>/dev/null) || hid=0
        [ "$hid" = "1" ] && return 0
        [ -n "$ssid" ] || continue
        printf '%s\n' "$bss" | grep -F "$(printf '\t')$ssid" >/dev/null 2>&1 && return 0
    done <<EOF
$2
EOF
    return 1
}

# Startup deference: the v1.0.1 helper owns the first <defer> seconds after the
# supplicant comes up (I16).
waited=0
while [ "$waited" -lt "$defer" ]; do
    active || exit 0
    sleep 5
    waited=$(( waited + 5 ))
done

cool_until=0
fail_streak=0
while active; do
    [ -e "$off_file" ] && { say 'kill-switch present; exiting'; exit 0; }
    state=$(supplicant_state) || state=
    if [ "$state" != "DISCONNECTED" ]; then
        [ "$state" = "COMPLETED" ] && fail_streak=0
        sleep "$tick"
        continue
    fi
    wps=$(wpa_cli -i "$iface" wps_get_status 2>/dev/null) || wps=
    case "$wps" in *'PBC Status: Active'*) sleep "$tick"; continue;; esac
    [ "$(date +%s)" -lt "$cool_until" ] && { sleep "$tick"; continue; }

    nets=$(wpa_cli -i "$iface" list_networks 2>/dev/null) || nets=
    [ -n "$nets" ] || { sleep "$tick"; continue; }

    # Repair the daemon disable drift for framework-enabled networks (V2).
    drift=$(printf '%s\n' "$nets" | while IFS="$(printf '\t')" read -r id s b f; do
        case "$id" in ''|*[!0-9]*) continue;; esac
        case "$f" in *TEMP-DISABLED*) continue;; esac
        case "$f" in *DISABLED*) printf '%s ' "$id";; esac
    done)
    drift=${drift% }
    enabled_n=0
    if [ -n "$drift" ]; then
        wcfg=$(dumpsys wifi 2>/dev/null) || wcfg=
        for id in $drift; do
            if framework_enabled "$id"; then
                wpa_cli -i "$iface" enable_network "$id" >/dev/null 2>&1 &&
                    enabled_n=$(( enabled_n + 1 ))
            fi
        done
        [ "$enabled_n" -gt 0 ] && say "re-enabled $enabled_n framework-enabled network(s)"
        nets=$(wpa_cli -i "$iface" list_networks 2>/dev/null) || nets=
    fi

    ids=$(eligible_enabled_ids "$nets") || ids=
    ids=${ids% }
    [ -n "$ids" ] || { sleep "$tick"; continue; }
    in_range "$ids" "$nets" || { sleep "$tick"; continue; }

    # Bounds (§3.2 step 6).
    last=0
    [ -f "$state_file" ] && last=$(win_prune; tail -n 1 "$state_file" 2>/dev/null) || last=0
    case "$last" in ''|*[!0-9]*) last=0;; esac
    now=$(date +%s)
    [ $(( now - last )) -lt "$min_gap" ] && { sleep "$tick"; continue; }
    [ "$(win_count)" -ge "$win_max" ] && { sleep "$tick"; continue; }

    order_recorded
    wpa_cli -i "$iface" reconnect >/dev/null 2>&1 || true
    say "reconnect issued (eligible set present in BSS cache)"

    # Outcome watch: 30 s to reach COMPLETED, else streak bookkeeping.
    watch=0; ok=0
    while [ "$watch" -lt 30 ]; do
        s=$(supplicant_state) || s=
        [ "$s" = "COMPLETED" ] && { ok=1; break; }
        sleep 3; watch=$(( watch + 3 ))
        active || { ok=1; break; }
    done
    if [ "$ok" = 1 ]; then
        fail_streak=0
    else
        fail_streak=$(( fail_streak + 1 ))
        [ "$fail_streak" -ge 3 ] && {
            cool_until=$(( $(date +%s) + backoff ))
            fail_streak=0
            say "no completion after 3 orders; backing off ${backoff}s"
        }
    fi
done
exit 0
