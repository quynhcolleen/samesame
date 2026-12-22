import sys

# Tiến trình quét ảnh nạp lại file này, nên chỉ import GTK khi thật sự chạy app.
if __name__ == "__main__":
    from .app import main

    sys.exit(main(sys.argv))
