# Triển khai một myCobot 280 Pi lên TwinOps

Tài liệu này ghi lại cách đã triển khai **một cánh tay myCobot 280 Pi** vào TwinOps, gồm:
- đọc dữ liệu thật từ robot,
- gửi telemetry lên backend,
- cấu hình backend sang chế độ external,
- hiển thị robot trên dashboard 3D,
- và lý do không dùng ROS cho phạm vi hiện tại.

> **Phạm vi an toàn:** hệ thống này chỉ **đọc** dữ liệu. Không có lệnh điều khiển động cơ, không bật/tắt nguồn, không gửi góc đặt, không có safety interlock. Không dùng tài liệu này để điều khiển cánh tay thật.

---

## 1. Kiến trúc đã dùng

```text
myCobot 280 Pi
  │  serial /dev/ttyAMA0, 1.000.000 baud
  ▼
pi_telemetry.py  (chạy trên Raspberry Pi của robot)
  │  HTTP POST mỗi ~2 giây
  ▼
FastAPI backend  :8000
  │  /api/integration/telemetry/ingest
  ▼
SQLite  digital_twin_real.db
  │  REST API
  ▼
React dashboard  :8080
  │  poll backend định kỳ
  ▼
3D twin + telemetry + risk + alerts
```

Điểm quan trọng:

- Robot không nói chuyện trực tiếp với frontend.
- Frontend không đọc serial.
- Pi chỉ gửi dữ liệu lên backend bằng HTTP JSON.
- Backend là nguồn dữ liệu duy nhất cho dashboard.
- Việc đọc robot là read-only.

---

## 2. Thông tin môi trường triển khai

Các giá trị dưới đây là ví dụ của lần triển khai đầu tiên. Khi làm robot khác, thay IP và `robot_id` tương ứng.

| Thành phần | Giá trị ví dụ |
| --- | --- |
| Robot | myCobot 280 Pi |
| Robot ID trên TwinOps | `Robot-01` |
| Pi user | `er` |
| Pi IP | `141.87.60.227` |
| Pi hostname | `er.ad.fh-albsig.de` |
| Serial port | `/dev/ttyAMA0` |
| Baud rate | `1000000` |
| Mac/backend IP | `141.87.60.135` (có thể đổi theo DHCP) |
| Backend URL | `http://<MAC_IP>:8000` |
| Ingest endpoint | `/api/integration/telemetry/ingest` |
| Dashboard | `http://localhost:8080` |

Không ghi token thật vào tài liệu hoặc commit lên git. Token chỉ nằm trong `.env.real` trên máy backend và `.twinops.env` trên Pi.

---

## 3. Điều kiện cần

### 3.1. Phía robot

- myCobot 280 Pi đã bật nguồn.
- Pi truy cập được qua SSH hoặc VNC.
- User `er` có quyền đọc serial.
- `pymycobot` đã cài.
- Robot đã được cấu hình để dùng serial nội bộ `/dev/ttyAMA0`.
- Pi đồng bộ thời gian qua NTP.

### 3.2. Phía backend

- Docker Desktop hoặc Docker Engine đang chạy trên Mac.
- Repo TwinOps đã có `.env.real`.
- Backend dùng chế độ external và DB thật.
- Cổng `8000` cho phép Pi truy cập.
- Mac có IP ổn định, hoặc có DNS trỏ đúng IP.

### 3.3. Kiểm tra nhanh kết nối

Từ Mac:

```bash
ping -c 3 141.87.60.227
nc -vz 141.87.60.227 22
```

Từ Pi, kiểm tra backend:

```bash
curl -s http://<MAC_IP>:8000/api/health
```

Nếu Pi không gọi được backend, xem lại firewall, IP Mac và việc Docker có đang publish cổng `8000` hay không.

---

## 4. Các bước đã thực hiện

### 4.1. Kiểm tra Pi và robot

Đăng nhập Pi:

```bash
ssh er@141.87.60.227
```

Kiểm tra Python và `pymycobot`:

```bash
python3 --version
python3 -c "import pymycobot; print(pymycobot.__version__)"
```

Lần triển khai đầu tiên dùng `pymycobot 3.9.9`.

Nếu chưa có:

```bash
python3 -m pip install --user pymycobot
```

Kiểm tra quyền serial:

```bash
ls -l /dev/ttyAMA0
id
```

Nếu user chưa thuộc nhóm `dialout`:

```bash
sudo usermod -aG dialout er
```

Sau đó logout/login lại để nhóm có hiệu lực.

### 4.2. Copy agent telemetry lên Pi

Từ máy phát triển:

```bash
scp scripts/pi_telemetry.py er@141.87.60.227:/home/er/pi_telemetry.py
```

Agent có các chức năng:

- mở serial tới myCobot;
- gọi `get_angles()`;
- gọi `get_servo_temps()`;
- tạo JSON đúng data contract;
- POST lên TwinOps nếu có `--post`;
- lặp lại nếu có `--loop N`.

Agent **không** gọi các hàm điều khiển như `send_angles()`, `power_on()` hay `set_free_mode()`.

### 4.3. Tạo file cấu hình trên Pi

Tạo `/home/er/.twinops.env`:

```bash
cd /home/er
install -m 600 /dev/null .twinops.env
nano .twinops.env
```

Nội dung:

```bash
TWINOPS_ROBOT_ID=Robot-01
TWINOPS_INGEST_URL=http://<MAC_IP>:8000/api/integration/telemetry/ingest
TWINOPS_INGEST_TOKEN=<TOKEN_GIONG_VOI_DT_INGEST_TOKEN>
TWINOPS_SERIAL_PORT=/dev/ttyAMA0
TWINOPS_BAUD=1000000
```

Lưu ý:

- `TWINOPS_ROBOT_ID` phải là một trong `Robot-01` … `Robot-03`.
- Mỗi robot vật lý phải dùng một ID khác nhau.
- Nếu copy nguyên file sang robot khác mà không đổi ID, tất cả sẽ ghi vào cùng một robot.
- `chmod 600` để token không đọc được bởi user khác.

### 4.4. Đọc thử dữ liệu thô

```bash
cd /home/er
set -a
. ./.twinops.env
set +a

python3 pi_telemetry.py --raw
```

Kết quả mong đợi có các nhóm:

- `angles`: sáu góc khớp;
- `coords`: tọa độ Cartesian;
- `servo_temps`: nhiệt độ servo;
- `servo_currents`;
- `servo_speeds`.

Trong lần triển khai thực tế:

- `get_angles()` hoạt động;
- `get_servo_temps()` hoạt động;
- `get_servo_currents()` không khả dụng;
- `get_servo_speeds()` trả về 0.

Vì vậy record gửi lên chỉ có góc khớp và nhiệt độ; current/vibration/tracking error để trống. Backend chấp nhận trường thiếu và analytics sẽ bỏ qua các thành phần không có dữ liệu.

### 4.5. Gửi thử một bản ghi

```bash
cd /home/er
set -a
. ./.twinops.env
set +a

python3 pi_telemetry.py --post
```

Phản hồi mong đợi từ backend:

```json
{
  "accepted": 1,
  "skipped_duplicates": 0,
  "rejected": [],
  "warnings": ["Assessments were refreshed for ingested telemetry."],
  "robots_updated": ["Robot-01"]
}
```

Nếu nhận `401`, kiểm tra token.
Nếu nhận `409`, backend đang ở chế độ mock thay vì external.
Nếu nhận `422`, kiểm tra `robot_id`, timestamp và mảng `joints`.

### 4.6. Chạy vòng lặp mỗi 2 giây

Cách đã dùng trong demo là `nohup`:

```bash
cd /home/er
set -a
. ./.twinops.env
set +a

nohup python3 /home/er/pi_telemetry.py --loop 2 --post \
  >> /home/er/twinops_telemetry.log 2>&1 &

echo $! > /home/er/.twinops_telemetry.pid
```

Kiểm tra:

```bash
ps -p "$(cat /home/er/.twinops_telemetry.pid)" -o pid,etime,args
tail -n 20 /home/er/twinops_telemetry.log
```

`--loop 2` nghĩa là sau mỗi chu kỳ đọc + POST, agent nghỉ 2 giây. Chu kỳ thực tế là:

```text
thời gian đọc serial + thời gian POST + 2 giây
```

Nên tần suất thực tế là **khoảng 2 giây/lần**, không cam kết chính xác 2.000 giây.

### 4.7. Cấu hình backend sang external

Trên Mac, file `.env.real` cần có:

```bash
DT_TELEMETRY_PROVIDER=external
DT_SIM_ENABLED=false
DT_DATABASE_URL=sqlite:////app/data/digital_twin_real.db
DT_INGEST_TOKEN=<TOKEN>
```

Khởi động/recreate backend **luôn kèm** `--env-file .env.real`:

```bash
docker compose --env-file .env.real up -d backend
```

Không dùng `docker compose up -d` không có `--env-file` nếu muốn giữ chế độ external, vì backend có thể bị recreate với cấu hình mock mặc định.

Nếu chỉ rebuild frontend và không muốn đụng backend:

```bash
docker compose build frontend
docker compose up -d --no-deps frontend
```

### 4.8. Kiểm tra end-to-end

Trên Mac:

```bash
curl -s http://localhost:8000/api/robots/Robot-01 \
  | python3 -m json.tool
```

Cần thấy:

- `data_source: "external"`;
- `simulated: false`;
- `latest_telemetry` có timestamp mới;
- `j1` … `j6` khớp với robot;
- `status` chuyển giữa `Online` / `Degraded` / `Offline` theo dữ liệu.

Kiểm tra telemetry tăng theo thời gian:

```bash
curl -s http://localhost:8000/api/robots/Robot-01/telemetry?range=15m \
  | python3 -m json.tool | head -60
```

Mở dashboard:

```text
http://localhost:8080/twin?robot=Robot-01
```

### 4.9. Đưa robot lên mô hình 3D

Phần 3D dùng URDF chính thức của Elephant Robotics, không dùng ROS ở runtime.

Các bước đã làm:

1. Copy bộ URDF/mesh `mycobot_280_pi` vào:
   `frontend/public/robot/urdf/mycobot_280_pi/`
2. Cài `urdf-loader` cho frontend.
3. Load URDF bằng `URDFLoader` và bind trực tiếp sáu joint:
   - `joint2_to_joint1` → `j1`
   - `joint3_to_joint2` → `j2`
   - `joint4_to_joint3` → `j3`
   - `joint5_to_joint4` → `j4`
   - `joint6_to_joint5` → `j5`
   - `joint6output_to_joint6` → `j6`
4. Sửa lỗi axis có khoảng trắng đầu trong URDF khiến `urdf-loader` parse thành `NaN`.
5. Sửa `joint1_pi.dae` và `joint5.dae`:
   - chuyển `<polygons>` (quad) sang `<triangles>`;
   - sửa material target bị trỏ sai trong `joint5.dae`.
6. Dùng `THREE.LoadingManager` để chỉ fit/scale model sau khi toàn bộ mesh load xong.
7. Thêm nút **Home pose** chỉ để xem trước tư thế mặc định trên mô hình 3D; nút này **không điều khiển robot thật**.

Lưu ý: bộ asset chính thức hiện có là `mycobot_280_pi`. Không tìm thấy bộ mesh riêng cho bản “2023 white” trong repo chính thức; nếu vỏ robot thực tế khác, cần bổ sung đúng URDF/DAE từ nhà sản xuất.

---

## 5. Dữ liệu agent gửi lên

Agent tạo record dạng:

```json
{
  "robot_id": "Robot-01",
  "timestamp": "2026-11-12T16:28:11.874570Z",
  "joints": [-90.08, -50.0, 153.45, -129.81, 3.86, 0.96],
  "temperature_c": 38.7,
  "mode": "UNKNOWN",
  "task": "idle",
  "connection_ok": true
}
```

Ý nghĩa:

| Trường | Nguồn |
| --- | --- |
| `robot_id` | `TWINOPS_ROBOT_ID` trên Pi |
| `timestamp` | UTC do Pi tạo |
| `joints` | `get_angles()` |
| `temperature_c` | max của `get_servo_temps()` |
| `mode` | hiện cố định `UNKNOWN` |
| `task` | hiện cố định `idle` |
| `connection_ok` | `true` khi đọc thành công |

Các trường `current_a`, `vibration_mm_s`, `tracking_error_deg`, `latency_ms` hiện không có từ robot nên không gửi. Backend và analytics xử lý trường thiếu, không thay bằng 0.

---

## 6. Tần suất lấy dữ liệu và độ trễ

- Pi đọc robot và POST mỗi **~2 giây**.
- Backend coi robot là **Offline** nếu không có mẫu mới trong **5 phút** ở chế độ external.
- Frontend poll backend:
  - chi tiết robot: **5 giây**;
  - biểu đồ telemetry: **10 giây**;
  - danh sách robot: **15 giây**.
- Frontend không poll robot trực tiếp.

Vì vậy dashboard có thể chậm hơn robot vài giây. Đây là độ trễ hiển thị, không phải độ trễ điều khiển.

---

## 7. Vận hành: dừng, tiếp tục, xem log

### Dừng gửi

```bash
cd /home/er

if [ -f .twinops_telemetry.pid ]; then
  kill "$(cat .twinops_telemetry.pid)" 2>/dev/null || true
  rm -f .twinops_telemetry.pid
fi

ps -eo pid,args | grep '[p]i_telemetry.py' || echo "telemetry stopped"
```

Nếu PID file sai:

```bash
ps -eo pid,args | grep '[p]i_telemetry.py'
kill <PID>
```

Dừng process nghĩa là dừng cả đọc serial lẫn gửi HTTP. Agent hiện không có cờ pause mềm.

### Tiếp tục gửi

```bash
cd /home/er
set -a
. /home/er/.twinops.env
set +a

nohup python3 /home/er/pi_telemetry.py --loop 2 --post \
  >> /home/er/twinops_telemetry.log 2>&1 &

echo $! > /home/er/.twinops_telemetry.pid
```

### Xem log

```bash
tail -f /home/er/twinops_telemetry.log
```

---

## 8. Khuyến nghị dùng systemd cho vận hành thật

Cách `nohup` phù hợp cho demo nhưng không tự khởi động lại sau reboot. Với robot chạy dài hạn, nên dùng systemd.

Tạo `/etc/systemd/system/twinops-telemetry.service`:

```ini
[Unit]
Description=TwinOps telemetry sender
After=network-online.target
Wants=network-online.target

[Service]
User=er
EnvironmentFile=/home/er/.twinops.env
ExecStart=/usr/bin/python3 /home/er/pi_telemetry.py --loop 2 --post
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Kích hoạt:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now twinops-telemetry
sudo systemctl status twinops-telemetry
journalctl -u twinops-telemetry -f
```

Lưu ý: nếu dùng systemd thì không chạy thêm bản `nohup`.

### Robot-03 composite: hai Pi / hai agent

Robot-03 (myCobot + myAGV) dùng **hai Raspberry Pi riêng**:

| Vai trò | IP (ví dụ) | Agent | `component` |
| --- | --- | --- | --- |
| Arm Pi (`/dev/ttyAMA0`) | `.1` (theo software) | `pi_arm_agent.py` | `arm` |
| AGV Pi (`/dev/ttyAMA2`) | `.222` (theo software) | `pi_agv_agent.py` | `agv` |

Cả hai POST cùng `TWINOPS_ROBOT_ID=Robot-03`; backend gộp sample theo `component`. **Không** chạy hai agent cùng `component` cho một robot.

Hai unit systemd (ví dụ trên arm Pi):

```ini
# /etc/systemd/system/twinops-arm.service
[Service]
User=er
EnvironmentFile=/home/er/.twinops.env
Environment=TWINOPS_ROBOT_ID=Robot-03
ExecStart=/usr/bin/python3 /home/er/pi_arm_agent.py --loop 2 --post --pose-hz 10 --telemetry-interval 2
Restart=always
RestartSec=5
```

Trên AGV Pi:

```ini
# /etc/systemd/system/twinops-agv.service
[Service]
User=er
EnvironmentFile=/home/er/.twinops.env
Environment=TWINOPS_ROBOT_ID=Robot-03
ExecStart=/usr/bin/python3 /home/er/pi_agv_agent.py --interval 2
Restart=always
RestartSec=5
```

---

## 9. Lỗi thường gặp

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
| --- | --- | --- |
| `401 Unauthorized` | Token thiếu/sai | Đối chiếu `TWINOPS_INGEST_TOKEN` với `DT_INGEST_TOKEN` |
| `409 Conflict` | Backend đang ở chế độ mock | Khởi động lại backend với `.env.real` |
| `422 unknown robot_id` | ID không thuộc `Robot-01…Robot-03` | Sửa `TWINOPS_ROBOT_ID` |
| `Cannot open /dev/ttyAMA0` | Sai port hoặc thiếu quyền | Kiểm tra `ls -l`, nhóm `dialout`, cấu hình serial |
| Robot `Offline` dù agent chạy | Không POST được lên backend | Kiểm tra IP Mac, firewall, Docker cổng `8000` |
| Dữ liệu đứng yên | Agent chết hoặc Mac đổi IP | Xem log, kiểm tra PID, cập nhật `.twinops.env` |
| Timestamp lệch/`delayed` | Pi sai giờ | Bật NTP: `timedatectl` / `systemd-timesyncd` |
| Nhiều robot ghi lẫn | Dùng chung `Robot-01` | Cấp `TWINOPS_ROBOT_ID` riêng cho từng Pi |
| Dashboard hiện “Mock data” | Không có robot external hoặc backend mock | Kiểm tra `data_source` và `.env.real` |

---

## 10. Vì sao không dùng ROS

### 10.1. Nhu cầu hiện tại

Ứng dụng chỉ cần:

- đọc sáu góc khớp;
- đọc nhiệt độ servo;
- gửi dữ liệu lên backend mỗi 2 giây;
- hiển thị trạng thái và tính toán risk/anomaly.

Không cần:

- motion planning;
- điều khiển động cơ;
- đồng bộ nhiều cảm biến;
- TF tree;
- rosbag;
- Nav2/MoveIt;
- multi-node orchestration.

### 10.2. myCobot 280 Pi đã có API serial trực tiếp

myCobot 280 Pi đi kèm Raspberry Pi và thư viện `pymycobot`. Chỉ cần:

```python
from pymycobot.mycobot280 import MyCobot280

robot = MyCobot280("/dev/ttyAMA0", 1000000)
angles = robot.get_angles()
```

Không cần ROS driver, DDS, workspace hay build system.

### 10.3. So sánh

| Tiêu chí | `pymycobot` + HTTP | ROS 2 |
| --- | --- | --- |
| Cài đặt trên Pi | Một file Python + `pymycobot` | ROS 2, DDS, workspace, build |
| Độ phức tạp vận hành | Thấp | Cao hơn |
| Debug | Log JSON, `curl` | `ros2 topic`, node graph, DDS discovery |
| Tài nguyên Pi | Thấp | Cao hơn |
| Giao tiếp với backend | HTTP JSON trực tiếp | Cần bridge/ROS adapter |
| Điều khiển robot | Không có trong phạm vi | Có thể dùng MoveIt/driver |
| Phù hợp demo read-only | Rất phù hợp | Thừa cho nhu cầu hiện tại |

### 10.4. Lý do chính

1. **Giảm bề mặt lỗi:** ít thành phần hơn, dễ kiểm tra một luồng duy nhất.
2. **Không cần build/colcon:** cập nhật agent chỉ là copy một file Python.
3. **Không cần DDS discovery:** tránh vấn đề network multicast, domain ID, firewall.
4. **Backend đã có HTTP contract:** ROS sẽ vẫn phải viết bridge sang cùng endpoint.
5. **Read-only:** không cần ROS control stack hoặc safety framework phức tạp.
6. **Tài nguyên Pi:** phù hợp với Pi onboard và tác vụ 2 giây/lần.
7. **URDF vẫn dùng được:** frontend đọc URDF trực tiếp bằng `urdf-loader`, không cần ROS parameter server.

### 10.5. Khi nào nên dùng ROS 2

Nên chuyển sang ROS 2 nếu sau này cần:

- điều khiển chuyển động có kiểm chứng;
- MoveIt 2 / motion planning;
- đồng bộ nhiều camera, force/torque sensor, gripper;
- TF tree và nhiều frame tọa độ;cách
- rosbag để tái hiện sự cố;
- fleet orchestration hoặc tích hợp robot khác hãng;
- chuẩn hóa message `sensor_msgs/JointState`.

Khi đó có thể giữ nguyên backend và thêm một ROS 2 bridge:

```text
ROS 2 /joint_states
  → bridge node
  → POST /api/integration/telemetry/ingest
```

Như vậy không cần viết lại toàn bộ dashboard hay data contract.

---

## 11. Giới hạn của cách triển khai hiện tại

- Không điều khiển robot.
- Không có authentication/authorization ngoài shared ingest token.
- Không có HTTPS; phù hợp mạng nội bộ, không phù hợp Internet công khai.
- SQLite phù hợp demo, chưa có retention job cho telemetry.
- Chưa có per-robot token.
- `mode` và `task` đang cố định, chưa lấy từ robot.
- Chưa lấy current/vibration/tracking error do `pymycobot` không cung cấp đầy đủ.
- 3D model dùng asset chính thức `mycobot_280_pi`; chưa xác nhận khác biệt vỏ “2023 white”.
- Chưa có ROS 2, MQTT, OPC UA hoặc safety PLC.

---

## 12. Checklist triển khai một robot mới

- [ ] Pi reachable qua SSH.
- [ ] `pymycobot` import được.
- [ ] `/dev/ttyAMA0` đọc được, user có quyền.
- [ ] `.twinops.env` có `TWINOPS_ROBOT_ID` riêng.
- [ ] `pi_telemetry.py --raw` trả đủ sáu góc.
- [ ] `pi_telemetry.py --post` trả `accepted: 1`.
- [ ] Backend chạy với `.env.real`, `data_source=external`.
- [ ] Dashboard hiện đúng robot, đúng joint, timestamp mới.
- [ ] Agent chạy loop 2 giây hoặc systemd.
- [ ] Log không có lỗi serial/HTTP lặp lại.
- [ ] Robot chuyển `Offline` sau khoảng 5 phút khi dừng agent.
- [ ] Không có hai agent dùng cùng `robot_id`.
