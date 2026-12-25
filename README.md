# Random Video Mixer — v1.3.0

**v1.3.0:** Thêm tùy chọn khi video khác tỷ lệ khung (ví dụ 21:9 vào khung 16:9): Viền đen, Cắt đầy khung hoặc Nền mờ. Hoàn tất file bằng đổi tên thay vì sao chép, giảm dung lượng ổ đĩa cần khi xuất và nhanh hơn với video dài. Lăn chuột trên menu và ô số chỉ cuộn trang, không còn đổi nhầm cài đặt; click để mở menu rồi chọn. Đọc kho source nhiều file nhanh hơn: đọc song song, hiện tiến độ và nhớ kết quả cho lần sau (chỉ đọc lại file mới hoặc đã đổi).

**v1.2.0:** Giao diện Emerald xanh lá, bố cục bốn thẻ đơn giản, tùy chọn nâng cao thu gọn, tổng quan và nút xuất luôn nhìn thấy. Tắt nhạc nền sẽ khóa toàn bộ phần nhạc mà vẫn giữ danh sách; có thể xuất theo số lượng hoặc nhập tên hàng loạt, xem trước tên, thêm tiền/hậu tố đúng từng ký tự.

**v1.1.1:** Hàng đợi hiển thị bộ mã hóa thực tế, thời gian xử lý và giờ hoàn thành dự kiến từng video, tổng ước tính và tổng thời gian đã chạy. Ước tính được cập nhật theo tiến độ thực tế, không lấy thời lượng video làm thời gian render.

**v1.1.0:** Giao diện Qt neon mới, sidebar, thẻ cấu hình bo góc, danh sách nhạc có kéo thả và nghe thử, tổng thời lượng trực tiếp. Giữ nguyên engine FFmpeg và tương thích data từ v1.0.x.

Ứng dụng Windows để ghép ngẫu nhiên các clip ngắn thành video dài, xuất hàng loạt theo từng bài nhạc. Không hiệu ứng chuyển cảnh, không upload lên máy chủ, không sửa hoặc xóa source gốc.

## Cài đặt bản portable (Windows 10/11 64-bit)

1. Vào **Releases** của repository, tải `RandomVideoMixer-Windows.zip` nếu đã có release. Nếu chưa có, vào **Actions → Build Windows portable → Run workflow**, chọn `main`. Nếu muốn tạo release, tích publish và nhập tag `v1.3.0`. Sau khi build chạy thành công, mở lượt chạy đó và tải artifact `RandomVideoMixer-Windows`. Giải nén cho đến khi thấy thư mục chứa `RandomVideoMixer.exe`.
2. Chạy `Setup-FFmpeg.bat` **một lần** để tải FFmpeg + FFprobe về thư mục `bin`. Cần Internet cho bước tải. Không cần quyền admin. Nếu đã cài FFmpeg trong PATH, có thể bỏ qua.
3. Mở `RandomVideoMixer.exe`. Từ đây xử lý video offline. Trong tab Giới thiệu, chọn Kiểm tra FFmpeg/GPU để xác minh.

> Đây là ứng dụng chưa ký số; bạn có thể gặp cảnh báo Windows SmartScreen. Chỉ chạy file bạn tin tưởng và tải từ repo của chính mình. Không vô hiệu hóa tính năng bảo mật Windows.

## Chạy mã nguồn / build riêng

- Cài Python 3.12 64-bit từ https://www.python.org/downloads/windows/.
- Giải nén hoặc clone repository. Chạy `Setup-FFmpeg.bat`, sau đó `Run-Source.bat` hoặc `py -3 main.py`.
- Cài giao diện Qt: `py -3 -m pip install PySide6-Essentials==6.8.3` (Run-Source.bat sẽ tự cài nếu thiếu). Kéo thả đã tích hợp sẵn.
- Để tự build exe portable: chạy `Build-Windows.bat`. Script cài build dependency và gọi PyInstaller. Thành phẩm trong `dist/RandomVideoMixer/`. **Giữ nguyên toàn bộ thư mục** khi chuyển máy.
- Để kiểm thử: `python -m unittest discover -s tests -v`. Cần FFmpeg trong PATH để chạy các bài integration. Workflow Windows chạy các bài kiểm thử trước khi build. Với một tag mới dạng `v1.3.0`, workflow sẽ tạo release và đính kèm zip sau khi build thành công.

## Hướng dẫn sử dụng

### 1. Chọn source video

- Mục **Tạo video**, nhấn **+ File** để chọn một hoặc nhiều clip (Ctrl/Shift) hoặc **+ Thư mục** để thêm kho source.
- Có thể thêm nhiều đường dẫn. Bật quét thư mục con nếu kho có nhiều cấp. File nguồn phổ biến: MP4, MOV, MKV, AVI, WebM, M4V, MTS, TS, WMV.
- Đường dẫn trùng lặp chỉ quét một lần; file hỏng bị bỏ qua và ghi vào nhật ký. Output phải tách khỏi thư mục nguồn; có thể chọn thư mục con output nhưng sẽ bị loại khỏi lần quét.
- Nếu chỉ có một source, bật lặp để tạo video dài. Khi đó không thể tránh lặp liền kề.

### 2. Chọn nhạc
- Bật **Dùng nhạc nền**. Chọn **Thêm file** để chọn từng file hoặc nhiều file; **+ Thư mục** để quét kho. Kéo thả file hoặc thư mục vào vùng nhạc; nhấn ▶ để mở bài bằng trình phát mặc định.
- Sau khi quét, cột Chọn hiển thị ô tích chọn, tên và thời lượng. Click vào cột Chọn để tích/bỏ tích; dùng ô tìm kiếm, chọn hoặc bỏ chọn tất cả kết quả lọc. Chỉ bài đã tích mới xuất.
- MP3, WAV, FLAC, M4A, AAC, OGG, OPUS và một số định dạng khác được hỗ trợ tùy FFmpeg.
- Nhạc mới thêm được chọn mặc định; bỏ chọn những bài không cần. Tắt nhạc nền để xuất không nhạc: toàn bộ phần chọn nhạc và các cài đặt chỉ dành cho nhạc sẽ mờ/khóa, danh sách đã chọn vẫn được giữ. App chuyển sang thời lượng tùy chỉnh; âm gốc của video vẫn tùy chọn độc lập trong Tùy chọn nâng cao.

### 3. Chọn thời lượng và số phiên bản

- `music`: video dài theo từng bài đã chọn; clip cuối được cắt.
- `custom`: nhập Giờ / Phút / Giây, tối đa 24 giờ. Nếu bài ngắn hơn, `Loop` lặp lại hoặc `Silence` để trống phần dư; bài dài hơn bị cắt ở thời lượng video.
- Số phiên bản / bài: chọn 1 cho mỗi bài một video; chọn 3 cho 3 video khác nhau mỗi bài. Ví dụ 15 bài x 1 = 15 video. Không nhạc: nhập số video trực tiếp. Nếu chọn Nhập danh sách tên, số lượng tự đếm theo các dòng có tên, không dùng ô số phiên bản.
- Tắt âm gốc mặc định, có thể bật giữ âm gốc và điều chỉnh âm lượng. Âm lượng music/source theo phần trăm.

### 4. Random (Tùy chọn nâng cao)

| Chế độ | Cách hoạt động |
|---|---|
| Normal | Xáo trộn riêng từng video, không lặp clip trong một vòng. |
| Smart | Ưu tiên clip có ít lượt dùng nhất; thống kê lưu qua các batch nếu bật cài đặt. |
| Unique | Dùng toàn kho chưa dùng trước khi bắt đầu vòng mới trong cùng batch. |

**Lặp khi dùng hết kho**: nếu không bật, batch không đủ source sẽ báo lỗi khi lập kế hoạch. Không lặp liên tiếp nếu có lựa chọn khác trong vòng. Không đảm bảo mọi video có thứ tự khác nhau tuyệt đối hoặc đủ điều kiện kiếm tiền YouTube.

### 5. Phương thức xử lý (Tùy chọn nâng cao)

| Phương thức | Giải thích |
|---|---|
| Auto | Kiểm tra Fast Mix trước. Nếu không phù hợp, thử GPU thực tế; nếu không có/có lỗi lúc chuẩn hóa, dùng CPU. Fast Mix gặp lỗi sẽ thử CPU. |
| Fast Mix | Ghép/remux H.264 tương thích không mã hóa lại hình ảnh. Nhanh, giữ chất lượng hình ảnh; cần chọn kích thước/FPS đúng source và tắt âm gốc. Cắt cuối theo gói video có thể lệch một số khung hình. |
| GPU Render | Chọn NVIDIA NVENC, AMD AMF hoặc Intel Quick Sync hoạt động. Render bằng phần cứng, phù hợp khi source khác thông số. Nếu không hỗ trợ, chọn Auto. |
| CPU Render | Dùng libx264, CRF 18, preset veryfast; tương thích rộng hơn, thường chậm hơn. |

Mặc định 1080p 30 FPS. Original lấy kích thước/FPS của source đầu tiên được chọn trong job; khi render, các clip khác được chuẩn hóa theo tùy chọn khung hình bên dưới, không bao giờ kéo giãn méo hình. Các preset 720p–4K dùng tỉ lệ 16:9. Cache chuẩn hóa theo đường dẫn, kích thước file, thời gian sửa file, cấu hình và bộ mã hóa; có thể tắt trong Tùy chọn nâng cao hoặc xóa trong Cài đặt. Cache cần dung lượng ổ đĩa.

**Khi video khác tỷ lệ khung** (trong thẻ Cấu hình video), ví dụ source 21:9 xuất ra 1080p 16:9:

| Tùy chọn | Kết quả |
|---|---|
| Viền đen (mặc định) | Giữ trọn hình, phần dư là viền đen. |
| Cắt đầy khung | Phóng to kín khung, cắt phần thừa ở rìa (21:9 mất khoảng 1/4 chiều ngang). |
| Nền mờ | Giữ trọn hình, phần dư là chính hình đó phóng to và làm mờ. Render chậm hơn. |

Muốn giữ nguyên 21:9, chọn độ phân giải Gốc và chỉ dùng source cùng tỷ lệ.

### 6. Đặt tên và xuất video

- **Theo tên file nhạc:** `Midnight Love.mp3` → `Midnight Love.mp4`. Nếu nhiều phiên bản của một bài, thêm _01, _02…
- **Tự đánh số:** nhập số video (không nhạc) hoặc số phiên bản/bài (có nhạc), tạo Video_001, Video_002…
- **Nhập danh sách tên:** dán mỗi dòng một tên, bỏ dòng trống, tự đếm số video. Nếu có nhạc, nhập đúng một tên cho mỗi bài đã chọn, theo thứ tự danh sách nhạc (từ trên xuống).
- Tiền tố/hậu tố là hai ô độc lập, để trống nếu không dùng. App nối nguyên văn với tên, không tự thêm dấu gạch ngang hoặc khoảng trắng. Ví dụ tiền tố `01. ` + tên `Midnight Love` + hậu tố ` (Remix)` → `01. Midnight Love (Remix).mp4`. Ký tự không hợp lệ trên Windows được đổi thành dấu gạch dưới; trùng tên được thêm số để không ghi đè.
- Tên xem trước và số video/thời lượng cập nhật trực tiếp.
- Chọn thư mục lưu. **Xem trước / lập hàng đợi** để kiểm tra tên, thời lượng và số clip; **Chạy hàng đợi** hoặc **Bắt đầu xuất** để xử lý.
- Hàng đợi hiển thị tiến độ và lỗi từng video. **Phương thức** là bộ mã hóa thực tế (Fast Mix, GPU NVIDIA/AMD/Intel QSV hoặc CPU x264), cập nhật nếu Auto đổi bộ mã hóa. **TG xử lý** và **Dự kiến xong** có dấu ~ khi đang ước tính, chuyển sang thời gian và giờ thực tế khi đã xong. Phần tổng kết giữ thời gian đã chạy của cả hàng đợi (gồm thời gian tạm dừng và các lượt chạy lại trong cùng hàng đợi). Dự báo tự cập nhật dựa trên tốc độ các job, chưa có số cho đến khi đủ dữ liệu; thời gian có thể thay đổi vì cache, source và phần cứng. Tạm dừng tại ranh giới tác vụ FFmpeg; Dừng hủy tiến trình FFmpeg, dọn file tạm, giữ video đã hoàn thành. Bấm Chạy hàng đợi để thử lại các job chưa hoàn thành trong phiên.
- Xuất tuần tự 1 video/lần. Bạn có thể thu nhỏ cửa sổ hoặc làm việc khác trong lúc xuất. Không tắt máy hay đóng app khi đang xuất.

### 7. Cài đặt, preset, lịch sử
- Light / Dark / System theo Windows, 7 màu chủ đạo. Mặc định Dark (xanh lá Emerald); nâng cấp từ bản cũ chuyển sang xanh lá nhưng giữ chế độ sáng/tối đã lưu. Sau đó có thể chọn màu bất kỳ và app ghi nhớ. Giao diện tiếng Việt; các tên mode tiếng Anh có chú thích. Nút Giao diện ở góc phải cho phép đổi nhanh giữa tối, sáng và hệ thống.
- Tự động lưu cấu hình mới nhất và danh sách nhạc được chọn, tùy chỉnh thông báo, cache, lịch sử.
- Tab Preset: lưu bộ cài đặt theo kênh, sau đó chọn Áp dụng.
- Tab Lịch sử: xem / mở video đã hoàn thành. Xóa lịch sử không xóa video.
- Tab Giới thiệu: thông tin phiên bản, hướng dẫn, kiểm tra bộ mã hóa CPU/GPU, đường dẫn thư mục data và dung lượng.
- Thư mục `data` cạnh ứng dụng chứa settings.json, presets.json, history.json, usage.json, cache/. Nếu không ghi được, ứng dụng dùng LOCALAPPDATA. Khi nâng cấp, giữ lại data/ và bin/. Xuất/nhập cấu hình JSON trong tab Cài đặt để sao lưu.

## Giới hạn & xử lý lỗi

- Nếu chưa có FFmpeg/FFprobe: chạy Setup-FFmpeg hoặc đặt executable vào bin/. Nếu tải thất bại, cài FFmpeg từ https://ffmpeg.org/download.html.
- GPU không hoạt động: cập nhật driver hoặc dùng CPU Render. Có encoder trong danh sách FFmpeg không đồng nghĩa card hỗ trợ; app kiểm tra bằng encode thử.
- Nếu Fast Mix báo lỗi, dùng Auto/CPU. Fast Mix chỉ cho các video có metadata H.264 tương đồng và có extradata hash trùng nhau. Các đặc điểm video bất thường (VFR, timestamp lỗi, file hỏng) vẫn có thể làm FFmpeg lỗi.
- Hãy để đủ không gian ổ đĩa cho file tạm, cache và file output; dùng SSD khi có thể. App không cam kết tốc độ hay kết quả bit chính xác ở mức khung hình; kiểm tra thành phẩm trước khi đăng.
- V1 không lưu hàng đợi đang chạy sau khi đóng app, không có xử lý song song, khay hệ thống riêng, thông báo âm thanh hay bản dịch UI tiếng Anh hoàn chỉnh. Khi cần tiếp tục, chọn lại batch và kiểm tra các video đã xong.
- App không tự đăng YouTube; dùng source/nhạc mà bạn có quyền sử dụng.
- Hỗ trợ: xuất log từ tab Hàng đợi, gửi kèm lỗi và thông số phần cứng; không gửi file nhạc/video nhạy cảm khi chưa cần.

## Cấu trúc mã nguồn

- `main.py`: mở GUI
- `rvm/app.py`: giao diện, nhạc, cài đặt, hàng đợi, preset
- `rvm/engine.py`: FFprobe, random planner, FFmpeg, cache, xuất video
- `tests/test_engine.py`: kiểm thử đơn vị và integration với clip/nhạc tổng hợp
- `scripts/build-windows.ps1`: build portable
- `.github/workflows/windows.yml`: GitHub Actions build và release
- `THIRD_PARTY_NOTICES.md`: giấy phép thư viện

## Privacy
Mọi xử lý diễn ra cục bộ. Chỉ bước thiết lập FFmpeg hoặc build dependency cần kết nối mạng. Không tự gửi nhật ký, source, file thành phẩm hoặc thông tin máy ra ngoài.

### Nâng cấp từ bản cũ
Giải nén ZIP mới vào một thư mục riêng. Sao chép thư mục `data` (nếu có) và `bin` từ bản cũ sang thư mục có EXE mới để giữ cài đặt, preset, lịch sử và FFmpeg. Không sao chép EXE hay thư mục `_internal` cũ. Có thể xóa cache cũ trong Cài đặt nếu cần.
