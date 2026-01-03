# ⚡ Lightning ON/OFF Bot

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

LND 노드 채널 상태를 모니터링하고 Discord로 ON/OFF 알림을 보내는 봇입니다.

## ✨ 기능

- 🔴 **채널 OFF 감지**: 채널 비활성화 시 Discord 멘션 알림
- 🟢 **채널 ON 감지**: 채널 복구 시 알림
- ⏱️ **주기적 체크**: 설정 가능한 주기로 자동 상태 확인 (기본 5분)
- 📊 **REST API 우선**: 정확한 채널 상태 감지
- 🌐 **Gossip 보완**: 추가 채널 모니터링
- 🕐 **타임존 지원**: 원하는 타임존 설정 가능

## 📋 요구사항

- Python 3.10+
- LND 노드 (Umbrel, RaspiBlitz, Start9 등)
- Discord Bot Token & Webhook URL

## 🚀 설치

### 1. 저장소 클론

```bash
git clone https://github.com/YOUR_USERNAME/lightning-onoff-bot.git
cd lightning-onoff-bot
```

### 2. 의존성 설치

```bash
pip install -r requirements.txt
```

### 3. gRPC Proto 파일 생성

```bash
# grpcio-tools 설치
pip install grpcio-tools

# googleapis 클론
git clone https://github.com/googleapis/googleapis.git

# LND proto 다운로드
curl -o lightning.proto https://raw.githubusercontent.com/lightningnetwork/lnd/master/lnrpc/lightning.proto

# Python 파일 생성
python -m grpc_tools.protoc \
  --proto_path=googleapis:. \
  --python_out=. \
  --grpc_python_out=. \
  lightning.proto

# googleapis 폴더 삭제 (선택)
rm -rf googleapis
```

### 4. 환경변수 설정

```bash
cp .env.example .env
nano .env
```

```env
DISCORD_BOT_TOKEN=your_token_here
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/xxx/xxx
LND_MACAROON_PATH=/path/to/readonly.macaroon
LND_TLS_CERT_PATH=/path/to/tls.cert
TIMEZONE=Asia/Seoul
```

### 5. 실행

```bash
python lightning_onoff_bot.py
```

## ⚙️ Umbrel 설정

```env
LND_MACAROON_PATH=/home/umbrel/umbrel/app-data/lightning/data/lnd/data/chain/bitcoin/mainnet/readonly.macaroon
LND_TLS_CERT_PATH=/home/umbrel/umbrel/app-data/lightning/data/lnd/tls.cert
```

## 🔧 Systemd 서비스 (자동 시작)

```bash
sudo nano /etc/systemd/system/lightning-onoff-bot.service
```

```ini
[Unit]
Description=Lightning ON/OFF Bot
After=network.target

[Service]
Type=simple
User=umbrel
WorkingDirectory=/home/umbrel/bots/lightning-onoff-bot
ExecStart=/usr/bin/python3 /home/umbrel/bots/lightning-onoff-bot/lightning_onoff_bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable lightning-onoff-bot
sudo systemctl start lightning-onoff-bot
```

### 서비스 관리

```bash
# 시작
sudo systemctl start lightning-onoff-bot

# 중지
sudo systemctl stop lightning-onoff-bot

# 재시작
sudo systemctl restart lightning-onoff-bot

# 상태 확인
sudo systemctl status lightning-onoff-bot

# 로그 보기
sudo journalctl -u lightning-onoff-bot -f
```

## 💬 Discord 명령어

| 명령어 | 별칭 | 설명 |
|--------|------|------|
| `!채널추가 <이름> <pubkey> [@멘션]` | `!add` | 노드 모니터링 추가 |
| `!채널삭제 <이름>` | `!del` | 노드 모니터링 삭제 |
| `!채널목록` | `!ls` | 등록된 노드 목록 |
| `!도움말` | `!h` | 도움말 |

### 예시

```
!채널추가 ACINQ 03864ef025fde8fb587d989186ce6a4a186895ee44a926bfc370e2c366597a3f8f @user
!채널목록
!채널삭제 ACINQ
```

## 📢 알림 예시

### 채널 OFF
```
⚡ 🔴 채널 OFF
@user

채널: ACINQ
시간: 2025-12-10 14:30:00
```

### 채널 ON
```
⚡ 🟢 채널 ON

채널: ACINQ
시간: 2025-12-10 14:35:00
```

## 🔒 보안

- `readonly.macaroon` 사용 권장 (최소 권한)
- `.env` 파일은 `.gitignore`에 포함되어 Git에 업로드되지 않음
- Discord Webhook URL 노출 주의

## 📁 파일 구조

```
lightning-onoff-bot/
├── lightning_onoff_bot.py    # 메인 봇 코드
├── lightning_pb2.py          # gRPC proto (생성 필요)
├── lightning_pb2_grpc.py     # gRPC proto (생성 필요)
├── channels_config.json      # 채널 설정 (자동 생성)
├── .env                      # 환경변수 (직접 생성)
├── .env.example              # 환경변수 예시
├── requirements.txt          # 의존성
├── README.md                 # 문서
├── LICENSE                   # MIT 라이선스
└── .gitignore               # Git 제외 파일
```

## 🤝 기여

Pull Request와 Issue를 환영합니다!

## 📄 라이선스

MIT License - 자유롭게 사용, 수정, 배포 가능

---

Made with ⚡ by mr.b
