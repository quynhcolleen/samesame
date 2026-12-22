# SameSame

App Linux tìm ảnh giống nhau trong một thư mục, hiện từng nhóm để bạn xóa bớt hoặc đi tiếp. Nhóm 2 ảnh được so cạnh nhau, nhóm từ 3 ảnh hiện dạng lưới để chọn nhiều ảnh cùng lúc.

## Chạy

```bash
python3 -m samesame
```

Mở thẳng một thư mục: `python3 -m samesame ~/Pictures`

Thêm vào menu ứng dụng: `./install.sh` (gỡ: `./install.sh --remove`). Menu trỏ tới thư mục này, nên nếu dời thư mục thì chạy lại lệnh.

Cần Python 3.13, GTK 4, libadwaita 1.7 trở lên và Pillow. Trên Ubuntu: `sudo apt install python3-gi gir1.2-adw-1 python3-pil`

## Phím tắt

| Phím | Việc |
|---|---|
| `1` / `2` | Nhóm 2 ảnh: xóa ảnh trái / phải |
| `1` đến `9` | Nhóm nhiều ảnh: đánh dấu hoặc bỏ đánh dấu ảnh |
| `Delete` | Nhóm nhiều ảnh: xóa các ảnh đã đánh dấu |
| `Space` | Tiếp theo, giữ tất cả |
| `Backspace` | Quay lại bước trước; nếu bước đó là xóa thì khôi phục ảnh |
| `Ctrl+Z` | Hoàn tác lần xóa gần nhất |

## Cần biết

- Ảnh bị xóa luôn vào Thùng rác. Ổ đĩa không có Thùng rác thì app báo lỗi và giữ nguyên ảnh.
- Trong một nhóm ảnh giống nhau, ảnh lớn nhất luôn đứng đầu.
- **Mức giống:** kéo về Na ná để bắt thêm ảnh chụp liên tiếp, về Y hệt để chỉ còn ảnh gần như y hệt.
- Ảnh bị cắt nhiều, lật gương hoặc chụp khác góc rõ rệt có thể không bắt được.
- Bỏ qua thư mục ẩn, symlink và hard link lặp lại của cùng một file.
- Định dạng: JPEG, PNG, WebP, GIF, BMP, TIFF, và AVIF, JXL, HEIC qua bộ đọc ảnh của hệ thống. HEIC chưa được thử với file thật.

## Test

```bash
python3 -m unittest
```

Test Thùng rác dùng Thùng rác thật, chỉ với file do test tự tạo rồi khôi phục lại.
