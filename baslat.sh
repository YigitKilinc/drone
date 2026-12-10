#!/usr/bin/env bash
# ==============================================================================
# baslat.sh — PX4 + Gazebo + MicroXRCEAgent + LLM + Executor + Parser + Mobile Bridge
# sistemini tek komutla sırayla başlatır, izler ve durdurur.
#
# Kullanım:
#   ./baslat.sh                  # PX4(Ankara) + Agent + LLM + Executor + Parser + Mobile Bridge
#   ./baslat.sh durdur           # Tüm çalışan süreçleri ve tmux oturumunu kapat
#   ./baslat.sh durum            # Çalışan bileşenlerin sağlık durumunu göster
#   ./baslat.sh derle            # ROS 2 paketlerini derle
#   ./baslat.sh qr               # Telefona bağlanma QR'ı (ortak token) terminalde göster
#   ./baslat.sh qr Ali           # Ali'ye özel QR (kişisel token ve rol); ad ya da id
#   ./baslat.sh qr Ali --png     # QR'ı terminal yerine görsel olarak aç
#   ./baslat.sh kullanicilar     # Kişisel kullanıcıları listele (ad, rol, id)
#   ./baslat.sh qr-kur           # QR için gereken 'qrcode' paketini proje içine (.qr_venv) kur
#   ./baslat.sh --help           # Tüm seçenekleri göster
#
# Ortam değişkeni seçenekleri:
#   DUNYA=ankara|default         Gazebo dünyası (varsayılan: ankara)
#   HARITA=0|1                   Harita düğümü de çalışsın mı (varsayılan: 0 — kapalı)
#   SAGLAYICI=yerel|osm|google   Harita sağlayıcısı (HARITA=1 iken, varsayılan: yerel)
#   MOBIL_KOPRU=1|0              mobile_bridge telsiz köprüsü (varsayılan: 1 — açık)
#   TOKEN=GIZLI                  Sabit telsiz token'ı (boş = her açılışta rastgele)
#   TLS=true|false               telsiz.launch.py destekliyorsa wss:// (varsayılan: true)
#   ORTAK_TOKEN_MODU=izleyici|operator|kapali
#                                Ortak token'ın yetkisi (varsayılan: izleyici = komut veremez;
#                                operatörler için Yönetici ekranından kişisel kullanıcı + QR)
#   ADMIN_TOKEN=ANAHTAR          Sabit yönetici anahtarı (boş = her açılışta rastgele)
#   SES=0|1                      Bilgisayar mikrofonu STT düğümü (varsayılan: 0)
#   NO_TMUX=0|1                  1 ise tmux yerine arka plan + logs/ modu (varsayılan: 0)
#   PX4_TEMIZ_ORTAM=1|0          PX4/Gazebo öncesi snap (VS Code) bulaşmasını temizle + ROS'u yükle
#                                (yoksa gz sim düşer / libgz-*.so bulunamaz) (varsayılan: 1)
#   PX4_DIR=/yol                 PX4-Autopilot dizini (boşsa proje içi, sonra ~/PX4-Autopilot)
# ==============================================================================
set -euo pipefail

KOK="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OTURUM="${OTURUM:-drone}"
LOG_DIZIN="$KOK/logs"

# Varsayılan seçenekler
DUNYA="${DUNYA:-ankara}"
HARITA="${HARITA:-0}"
SAGLAYICI="${SAGLAYICI:-yerel}"
MOBIL_KOPRU="${MOBIL_KOPRU:-1}"
TOKEN="${TOKEN:-}"
ORTAK_TOKEN_MODU="${ORTAK_TOKEN_MODU:-izleyici}"
ADMIN_TOKEN="${ADMIN_TOKEN:-}"
QR_BEKLE="${QR_BEKLE:-0}"   # QR komutu köprü adresini en çok bu kadar sn bekler (tmux'ta 90)
ADRES_DOSYASI="$HOME/.config/drone_telsiz/adres.txt"
TLS="${TLS:-true}"
SES="${SES:-0}"
NO_TMUX="${NO_TMUX:-0}"
export PX4_TEMIZ_ORTAM="${PX4_TEMIZ_ORTAM:-1}"
LLM_PORT="${LLM_PORT:-8080}"

export PATH="$HOME/.local/bin:$PATH"

ros_distro_bul() {
    if [ -n "${ROS_DISTRO:-}" ] && [ -f "/opt/ros/$ROS_DISTRO/setup.bash" ]; then
        echo "$ROS_DISTRO"
        return
    fi
    if [ -f "/opt/ros/lyrical/setup.bash" ]; then
        echo "lyrical"
        return
    fi
    local ilk
    ilk="$(ls -1d /opt/ros/*/setup.bash 2>/dev/null | head -n 1 || true)"
    if [ -n "$ilk" ]; then
        basename "$(dirname "$ilk")"
        return
    fi
    echo "lyrical"
}

px4_dizin_bul() {
    if [ -n "${PX4_DIR:-}" ] && [ -d "$PX4_DIR" ]; then
        echo "$PX4_DIR"
    elif [ -d "$KOK/PX4-Autopilot" ]; then
        echo "$KOK/PX4-Autopilot"
    elif [ -d "$HOME/PX4-Autopilot" ]; then
        echo "$HOME/PX4-Autopilot"
    else
        echo ""
    fi
}

ROS_DISTRO_SECILI="$(ros_distro_bul)"
PX4_DIZIN="$(px4_dizin_bul)"
VENV_SITE="$(ls -1d "$KOK"/venv/lib/python*/site-packages 2>/dev/null | head -n 1 || true)"

ros_ortam_komutu() {
    local k="export PATH=\"$HOME/.local/bin:\$PATH\""
    k="$k && source /opt/ros/$ROS_DISTRO_SECILI/setup.bash"
    if [ -f "$KOK/ros2_ws/install/setup.bash" ]; then
        k="$k && source \"$KOK/ros2_ws/install/setup.bash\""
    fi
    if [ -n "$VENV_SITE" ]; then
        k="$k && export PYTHONPATH=\"\${PYTHONPATH:+\$PYTHONPATH:}$VENV_SITE\""
    fi
    echo "$k"
}

px4_komutu() {
    # temiz_ortam.sh: snap (VS Code) bulaşmasını temizler, ROS'un gz kütüphanelerini yükler
    if [ "$DUNYA" = "ankara" ] && [ -x "$KOK/simulasyon/gazebo_ankara.sh" ]; then
        echo "PX4_DIR=\"$PX4_DIZIN\" \"$KOK/simulasyon/gazebo_ankara.sh\""
    else
        echo "source \"$KOK/simulasyon/temiz_ortam.sh\" && cd \"$PX4_DIZIN\" && PX4_HOME_LAT=${PX4_HOME_LAT:-39.9208} PX4_HOME_LON=${PX4_HOME_LON:-32.8541} PX4_HOME_ALT=${PX4_HOME_ALT:-850} HEADLESS=${HEADLESS:-} make px4_sitl gz_x500"
    fi
}

executor_komutu() {
    if [ "$HARITA" = "1" ]; then
        echo "GOOGLE_MAPS_API_KEY=${GOOGLE_MAPS_API_KEY:-} ros2 launch map_tools harita_bringup.launch.py saglayici:=$SAGLAYICI"
    else
        echo "ros2 run mission_executor executor"
    fi
}

telsiz_launch_komutu() {
    local cmd="ros2 launch mobile_bridge telsiz.launch.py"
    if [ -n "$TOKEN" ]; then
        cmd="$cmd token:=$TOKEN"
    fi
    local launch_dosya="$KOK/ros2_ws/src/mobile_bridge/launch/telsiz.launch.py"
    if [ -f "$launch_dosya" ] && grep -q "DeclareLaunchArgument('ortak_token_modu'" "$launch_dosya"; then
        cmd="$cmd ortak_token_modu:=$ORTAK_TOKEN_MODU"
        if [ -n "$ADMIN_TOKEN" ]; then
            cmd="$cmd admin_token:=$ADMIN_TOKEN"
        fi
    fi
    if [ -f "$launch_dosya" ] && grep -q "DeclareLaunchArgument('tls'" "$launch_dosya"; then
        cmd="$cmd tls:=$TLS"
    fi
    echo "$cmd"
}

yardim_goster() {
    sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed '$d' | sed 's/^# \{0,1\}//'
}

# ------------------------------------------------------------------------------
# QR: köprünün yazdığı adres (~/.config/drone_telsiz/adres.txt) -> telefonla okutulacak QR
# ------------------------------------------------------------------------------
qr_python_bul() {
    local aday
    for aday in "$KOK/.qr_venv/bin/python" "$KOK/venv/bin/python" python3; do
        if command -v "$aday" >/dev/null 2>&1 && "$aday" -c 'import qrcode' >/dev/null 2>&1; then
            echo "$aday"
            return 0
        fi
    done
    return 1
}

qr_kur() {
    echo "📦 QR paketi proje içine kuruluyor ($KOK/.qr_venv)..."
    python3 -m venv "$KOK/.qr_venv"
    "$KOK/.qr_venv/bin/pip" install --quiet "qrcode[pil]"
    echo "✅ Hazır. Şimdi: ./baslat.sh qr"
}

# qr_komutu [kullanıcı adı|id] [--png]
qr_komutu() {
    local ad="" png=0 a
    for a in "$@"; do
        case "$a" in
            --png) png=1 ;;
            *) ad="$a" ;;
        esac
    done

    local py
    if ! py="$(qr_python_bul)"; then
        echo "❌ 'qrcode' Python paketi yok. Kurulum (birini seçin):"
        echo "   ./baslat.sh qr-kur              (proje içinde .qr_venv; önerilir)"
        echo "   sudo apt install python3-qrcode"
        return 1
    fi

    local sn=0
    while [ ! -s "$ADRES_DOSYASI" ] && [ "$sn" -lt "$QR_BEKLE" ]; do
        [ "$sn" -eq 0 ] && echo "⏳ Telsiz köprüsünün adresi bekleniyor (en çok $QR_BEKLE sn)..."
        sleep 1
        sn=$((sn + 1))
    done
    if [ ! -s "$ADRES_DOSYASI" ]; then
        echo "❌ Telsiz köprüsü çalışmıyor (adres dosyası yok: $ADRES_DOSYASI)."
        echo "   Önce ./baslat.sh ile başlatın; MOBIL_KOPRU=0 ise köprü hiç açılmaz."
        return 1
    fi

    local arglar=()
    [ "$png" -eq 0 ] && arglar+=(--terminal)
    [ -n "$ad" ] && arglar+=(--kullanici "$ad")
    "$py" "$KOK/scripts/qr_olustur.py" "${arglar[@]}"

    echo ""
    if [ -n "$ad" ]; then
        echo "🔐 Bu QR yalnızca '$ad' içindir (kişisel token içerir); başkasına göstermeyin."
    else
        echo "ℹ️  Bu QR ORTAK token'dır; varsayılan modda (ortak_token_modu=izleyici) telefon yalnızca"
        echo "   İZLEYİCİ olur. Komut verecek kişiler için: uygulamada Yönetici → Kullanıcılar → Ekle,"
        echo "   sonra: ./baslat.sh qr <ad>   (kişiye özel QR)"
    fi
    echo "   Telefonda: menü → 'QR ile bağlan'. Yönetici anahtarı 'telsiz' penceresinde/logunda yazar."
}

kullanicilari_listele() {
    local py
    if ! py="$(qr_python_bul)"; then
        # liste için qrcode gerekmez ama script içe aktarmayı dener: düz python3 yeterli
        py="python3"
    fi
    "$py" "$KOK/scripts/qr_olustur.py" --liste
}

durum_goster() {
    echo "================ SİSTEM DURUMU ================"
    if command -v tmux >/dev/null 2>&1 && tmux has-session -t "$OTURUM" 2>/dev/null; then
        echo "✅ tmux oturumu ('$OTURUM') aktif:"
        tmux list-windows -t "$OTURUM" -F "   - #I: #W"
    else
        echo "⚪ tmux oturumu ('$OTURUM') çalışmıyor."
    fi

    if pgrep -f "MicroXRCEAgent" >/dev/null 2>&1; then
        echo "✅ MicroXRCEAgent çalışıyor (UDP 8888)"
    else
        echo "❌ MicroXRCEAgent çalışmıyor"
    fi

    if curl -fsS "http://127.0.0.1:$LLM_PORT/health" >/dev/null 2>&1; then
        echo "✅ llama-server sağlıklı (http://127.0.0.1:$LLM_PORT)"
    else
        echo "❌ llama-server yanıt vermiyor (port $LLM_PORT)"
    fi

    if pgrep -f "05_parser_node.py" >/dev/null 2>&1; then
        echo "✅ LLM parser düğümü (05_parser_node.py) çalışıyor"
    else
        echo "❌ LLM parser düğümü çalışmıyor"
    fi

    if pgrep -f "telsiz_koprusu" >/dev/null 2>&1; then
        echo "✅ Mobil telsiz köprüsü (mobile_bridge) çalışıyor (port 8765)"
    else
        echo "❌ Mobil telsiz köprüsü çalışmıyor"
    fi
    echo "==============================================="
}

durdur_hepsi() {
    echo "🛑 Tüm drone sistemi durduruluyor..."
    if command -v tmux >/dev/null 2>&1 && tmux has-session -t "$OTURUM" 2>/dev/null; then
        tmux kill-session -t "$OTURUM"
        echo "   - tmux oturumu '$OTURUM' kapatıldı."
    fi
    rm -f "$ADRES_DOSYASI"
    pkill -f "05_parser_node.py" 2>/dev/null || true
    pkill -f "11_stt_node.py" 2>/dev/null || true
    pkill -f "telsiz_koprusu" 2>/dev/null || true
    pkill -f "harita_node" 2>/dev/null || true
    pkill -f "mission_executor" 2>/dev/null || true
    pkill -f "llama-server" 2>/dev/null || true
    pkill -f "MicroXRCEAgent" 2>/dev/null || true
    pkill -f "px4_sitl|bin/px4" 2>/dev/null || true
    echo "✅ Temizlendi."
}

derle_hepsi() {
    echo "🛠️ ROS 2 çalışma alanı derleniyor ($ROS_DISTRO_SECILI)..."
    # shellcheck disable=SC1090
    source "/opt/ros/$ROS_DISTRO_SECILI/setup.bash"
    cd "$KOK/ros2_ws"
    colcon build --symlink-install
    echo "✅ Derleme tamamlandı."
}

on_kontroller() {
    if [ ! -f "/opt/ros/$ROS_DISTRO_SECILI/setup.bash" ]; then
        echo "❌ ROS 2 bulunamadı: /opt/ros/$ROS_DISTRO_SECILI/setup.bash"
        exit 1
    fi
    if [ ! -f "$KOK/ros2_ws/install/setup.bash" ]; then
        echo "⚠️  ros2_ws derlenmemiş görünüyor. Önce './baslat.sh derle' çalıştırın."
        exit 1
    fi
    if [ -z "$PX4_DIZIN" ]; then
        echo "❌ PX4-Autopilot bulunamadı ($KOK/PX4-Autopilot veya $HOME/PX4-Autopilot)."
        exit 1
    fi
    if ! command -v MicroXRCEAgent >/dev/null 2>&1; then
        echo "❌ MicroXRCEAgent PATH içinde bulunamadı."
        exit 1
    fi
}

tmux_ile_baslat() {
    if tmux has-session -t "$OTURUM" 2>/dev/null; then
        echo "ℹ️  '$OTURUM' oturumu zaten çalışıyor. Bağlanılıyor..."
        echo "   (Yeniden başlatmak için önce: ./baslat.sh durdur)"
        exec tmux attach -t "$OTURUM"
    fi

    local ROS_SRC PX4_CMD EXEC_CMD TELSIZ_CMD
    ROS_SRC="$(ros_ortam_komutu)"
    PX4_CMD="$(px4_komutu)"
    EXEC_CMD="$(executor_komutu)"
    TELSIZ_CMD="$(telsiz_launch_komutu)"

    local LLM_BEKLE="echo '⏳ LLM sunucusu (port $LLM_PORT) bekleniyor...'; \
for i in \$(seq 1 60); do curl -fsS http://127.0.0.1:$LLM_PORT/health >/dev/null 2>&1 && break; sleep 1; done"

    echo "🚀 Sistem '$OTURUM' tmux oturumunda sırayla başlatılıyor..."

    # 1. PX4 SITL + Gazebo
    tmux new-session -d -s "$OTURUM" -n px4 \
        "cd \"$KOK\" && $PX4_CMD; exec bash"

    # 2. MicroXRCEAgent
    tmux new-window -t "$OTURUM" -n agent \
        "export PATH=\"$HOME/.local/bin:\$PATH\"; sleep 2; MicroXRCEAgent udp4 -p 8888; exec bash"

    # 3. LLM Sunucusu (llama-server)
    tmux new-window -t "$OTURUM" -n llm \
        "cd \"$KOK\" && ./llm/baslat_llm_server.sh; exec bash"

    # 4. Görev Yürütücü
    tmux new-window -t "$OTURUM" -n executor \
        "cd \"$KOK\" && $ROS_SRC && sleep 6 && $EXEC_CMD; exec bash"

    # 5. LLM Komut Ayrıştırıcı (LLM hazır olunca başlar)
    tmux new-window -t "$OTURUM" -n parser \
        "cd \"$KOK\" && $ROS_SRC && $LLM_BEKLE && python3 llm/05_parser_node.py; exec bash"

    # 6. Mobil Telsiz Köprüsü (mobile_bridge)
    if [ "$MOBIL_KOPRU" = "1" ]; then
        rm -f "$ADRES_DOSYASI"   # önceki çalışmadan kalan eski token'lı adres QR'a girmesin
        tmux new-window -t "$OTURUM" -n telsiz \
            "cd \"$KOK\" && $ROS_SRC && sleep 8 && $TELSIZ_CMD; exec bash"
        # 6b. Telefon için QR (köprü adresini yazınca otomatik çizilir)
        tmux new-window -t "$OTURUM" -n qr \
            "cd \"$KOK\" && QR_BEKLE=90 \"$KOK/baslat.sh\" qr; echo ''; \
             echo 'Kişiye özel QR : ./baslat.sh qr <ad>     Kullanıcılar: ./baslat.sh kullanicilar'; exec bash"
    fi

    # 7. Opsiyonel: PC Mikrofonu STT
    if [ "$SES" = "1" ]; then
        tmux new-window -t "$OTURUM" -n ses \
            "cd \"$KOK\" && $ROS_SRC && sleep 8 && python3 llm/11_stt_node.py; exec bash"
    fi

    # 8. Komut ve İzleme Terminali
    tmux new-window -t "$OTURUM" -n komut \
        "cd \"$KOK\" && $ROS_SRC && echo '==================================================' && \
         echo '✅ Drone sistemi başlatıldı (tmux oturumu: $OTURUM)' && \
         echo '  Pencere geçiş : Ctrl+B sonra pencere numarası veya n/p' && \
         echo '  Çıkış (arka)  : Ctrl+B sonra d' && \
         echo '  Hepsini kapat : ./baslat.sh durdur' && \
         echo '  Örnek komut   : ./scripts/metin_gonder.sh \"5 metre kalk\"' && \
         echo '  Telefon QR    : ./baslat.sh qr   (kişiye özel: ./baslat.sh qr Ali)' && \
         echo '  Geri bildirim : ros2 topic echo /drone/feedback' && \
         echo '==================================================' && exec bash"

    if [ "$MOBIL_KOPRU" = "1" ]; then
        tmux select-window -t "$OTURUM:qr"
    else
        tmux select-window -t "$OTURUM:komut"
    fi
    exec tmux attach -t "$OTURUM"
}

arka_planda_baslat() {
    mkdir -p "$LOG_DIZIN"
    local PIDS=()
    temizle() {
        echo ""
        echo "🛑 Kapatılıyor..."
        for pid in "${PIDS[@]:-}"; do
            kill "$pid" 2>/dev/null || true
        done
        exit 0
    }
    trap temizle INT TERM EXIT

    local ROS_SRC PX4_CMD EXEC_CMD TELSIZ_CMD
    ROS_SRC="$(ros_ortam_komutu)"
    PX4_CMD="$(px4_komutu)"
    EXEC_CMD="$(executor_komutu)"
    TELSIZ_CMD="$(telsiz_launch_komutu)"

    echo "🚀 tmux olmadan arka plan modunda başlatılıyor (loglar: $LOG_DIZIN)..."

    echo "  [1/6] PX4 SITL + Gazebo başlatılıyor..."
    bash -c "cd \"$KOK\" && $PX4_CMD" >"$LOG_DIZIN/px4.log" 2>&1 &
    PIDS+=($!)
    sleep 3

    echo "  [2/6] MicroXRCEAgent başlatılıyor..."
    MicroXRCEAgent udp4 -p 8888 >"$LOG_DIZIN/agent.log" 2>&1 &
    PIDS+=($!)
    sleep 1

    echo "  [3/6] LLM Sunucusu (llama-server) başlatılıyor..."
    bash -c "cd \"$KOK\" && ./llm/baslat_llm_server.sh" >"$LOG_DIZIN/llm.log" 2>&1 &
    PIDS+=($!)

    echo "        ⏳ LLM /health bekleniyor..."
    for _ in $(seq 1 60); do
        if curl -fsS "http://127.0.0.1:$LLM_PORT/health" >/dev/null 2>&1; then
            echo "        ✅ LLM hazır."
            break
        fi
        sleep 1
    done

    echo "  [4/6] Mission Executor başlatılıyor..."
    bash -c "cd \"$KOK\" && $ROS_SRC && $EXEC_CMD" >"$LOG_DIZIN/executor.log" 2>&1 &
    PIDS+=($!)
    sleep 2

    echo "  [5/6] LLM Parser (05_parser_node.py) başlatılıyor..."
    bash -c "cd \"$KOK\" && $ROS_SRC && python3 llm/05_parser_node.py" >"$LOG_DIZIN/parser.log" 2>&1 &
    PIDS+=($!)
    sleep 2

    if [ "$MOBIL_KOPRU" = "1" ]; then
        echo "  [6/6] Mobil Telsiz Köprüsü (mobile_bridge) başlatılıyor..."
        rm -f "$ADRES_DOSYASI"
        bash -c "cd \"$KOK\" && $ROS_SRC && $TELSIZ_CMD" >"$LOG_DIZIN/telsiz.log" 2>&1 &
        PIDS+=($!)
        sleep 4
        echo ""
        grep -E "ws://|wss://|Telsiz köprüsü hazır|Yönetici anahtarı" "$LOG_DIZIN/telsiz.log" || \
            echo "ℹ️  Telsiz adresi için bak: tail -f $LOG_DIZIN/telsiz.log"
        QR_BEKLE=20 qr_komutu || true
    fi

    if [ "$SES" = "1" ]; then
        echo "  [+] PC Mikrofon STT (11_stt_node.py) başlatılıyor..."
        bash -c "cd \"$KOK\" && $ROS_SRC && python3 llm/11_stt_node.py" >"$LOG_DIZIN/ses.log" 2>&1 &
        PIDS+=($!)
    fi

    echo ""
    echo "✅ Tüm servisler çalışıyor. Logları izlemek için: tail -f $LOG_DIZIN/*.log"
    echo "🛑 Tümünü durdurmak için Ctrl+C'ye basın."
    wait
}

# Ana yönlendirme
KOMUT="${1:-baslat}"
case "$KOMUT" in
    -h|--help|help|yardim)
        yardim_goster
        ;;
    durdur|stop)
        durdur_hepsi
        ;;
    durum|status)
        durum_goster
        ;;
    derle|build)
        derle_hepsi
        ;;
    qr)
        shift
        qr_komutu "$@"
        ;;
    kullanicilar|kullanıcılar|users)
        kullanicilari_listele
        ;;
    qr-kur)
        qr_kur
        ;;
    baslat|start)
        on_kontroller
        if [ "$NO_TMUX" = "0" ] && command -v tmux >/dev/null 2>&1; then
            tmux_ile_baslat
        else
            if [ "$NO_TMUX" = "0" ]; then
                echo "ℹ️  tmux kurulu değil (kurmak için: sudo apt install tmux); arka plan moduna geçiliyor."
            fi
            arka_planda_baslat
        fi
        ;;
    *)
        echo "❌ Bilinmeyen komut: $KOMUT"
        yardim_goster
        exit 1
        ;;
esac