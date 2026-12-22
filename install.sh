#!/bin/sh
# Thêm SameSame vào menu ứng dụng của người dùng hiện tại. Gỡ bằng: ./install.sh --remove
set -eu
id=local.samesame.SameSame
here=$(cd "$(dirname "$0")" && pwd)
share=${XDG_DATA_HOME:-$HOME/.local/share}
desktop=$share/applications/$id.desktop
icon=$share/icons/hicolor/scalable/apps/$id.svg

if [ "${1:-}" = "--remove" ]; then
    rm -f "$desktop" "$icon"
    echo "Đã gỡ SameSame khỏi menu ứng dụng."
    exit 0
fi

if ! /usr/bin/python3 -c '
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw
import PIL
assert (Adw.MAJOR_VERSION, Adw.MINOR_VERSION) >= (1, 7)
' 2>/dev/null; then
    echo "Thiếu thư viện (cần libadwaita 1.7 trở lên). Cài bằng:" >&2
    echo "  sudo apt install python3-gi gir1.2-adw-1 python3-pil" >&2
    exit 1
fi

mkdir -p "$(dirname "$desktop")" "$(dirname "$icon")"
cp "$here/data/$id.svg" "$icon"
touch "$share/icons/hicolor"  # để hệ thống nhận ra icon mới
cat > "$desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SameSame
Comment=Tìm và dọn ảnh giống nhau
Exec=/usr/bin/python3 -m samesame
Path=$here
Icon=$id
Categories=Graphics;Photography;
Keywords=ảnh;trùng;giống;duplicate;photo;
StartupNotify=true
EOF
echo "Xong. Mở SameSame từ menu ứng dụng."
