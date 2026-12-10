# temiz_ortam.sh — `source` edilir: PX4/Gazebo için ortamı hazırlar.
#  1) VS Code (snap) terminalinden miras kalan değişkenleri atar; bunlar `gz sim`'i
#     libpthread / GLIBC_PRIVATE hatasıyla düşürür.
#  2) ROS'u yükler: PX4 ikilisi ROS'un gz kütüphanelerine (/opt/ros/<dagitim>/opt/gz_*_vendor)
#     bağlıdır, yoksa "libgz-utils2.so.2: cannot open shared object file" hatası verir.
# Kapatmak için: PX4_TEMIZ_ORTAM=0

if [ "${PX4_TEMIZ_ORTAM:-1}" = "1" ]; then
    for _v in $(compgen -e); do
        case "$_v" in
            SNAP | SNAP_* | GTK_PATH | GTK_EXE_PREFIX | GTK_IM_MODULE_FILE | GIO_MODULE_DIR \
                | GDK_PIXBUF_MODULE_FILE | GDK_PIXBUF_MODULEDIR | LOCPATH)
                unset "$_v"
                ;;
        esac
    done
    unset _v
    if [ -n "${LD_LIBRARY_PATH:-}" ]; then
        LD_LIBRARY_PATH="$(printf '%s' "$LD_LIBRARY_PATH" | tr ':' '\n' | grep -v '/snap/' | paste -sd: - || true)"
        export LD_LIBRARY_PATH
    fi
    if [ -z "${ROS_DISTRO:-}" ]; then
        _ros="$(ls -1d /opt/ros/*/setup.bash 2>/dev/null | head -n 1 || true)"
        if [ -n "$_ros" ]; then
            _u_acik=0
            case "$-" in *u*) _u_acik=1; set +u ;; esac
            # shellcheck disable=SC1090
            . "$_ros"
            [ "$_u_acik" = "1" ] && set -u
            unset _u_acik
        fi
        unset _ros
    fi
fi
