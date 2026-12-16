# 미국주식 단타 자동매매 (토스증권 Open API 대응)

장 시작 후 시가 범위를 돌파하면 매수하고, 손절·익절·장마감 청산으로 **당일 안에 끝내는** 단타 봇입니다.
같은 코드로 **백테스트 → 모의매매 → 토스 드라이런 → 실매매** 순서로 단계를 올립니다.

> ⚠️ 투자 손실 책임은 본인에게 있습니다. 반드시 백테스트와 모의매매로 충분히 검증한 뒤 소액으로 시작하세요.

## 전략: ORB(시가 범위 돌파) + VWAP
| 항목 | 규칙 |
|---|---|
| 시가 범위 | 09:30~09:45(ET) 고가/저가 |
| 매수 | 5분봉 종가가 범위 고가를 **새로** 돌파 + VWAP 위 + 거래량 ≥ 당일 평균×1.2 |
| 필터 | 범위 폭이 0.3%~4% 일 때만 |
| 손절 | max(범위 저가, 진입가 − 범위폭×0.75) |
| 익절 | 진입가 + 손절폭×2 (손익비 2:1) |
| 본전 이동 | +1R 도달 시 손절을 진입가로 |
| 시간 | 15:00 이후 신규 진입 금지, **15:50 전량 청산** (오버나잇 없음) |
| 횟수 | 종목당 하루 1회, 하루 최대 6회 |

**기존 보유 주식 보호:** 봇은 자기가 산 주식만 팔아요. 장 시작 때 이미 갖고 있는 종목은 `SYMBOLS`에 있어도 매매하지 않아요. 수량과 손실 한도는 계좌 전체가 아니라 `BOT_CAPITAL`(봇 운용 한도, USD) 기준으로 계산해요.

리스크 관리: 1회 최대 손실 BOT_CAPITAL의 0.5%, 종목 비중 20%, **일일 손실 2% 시 전량 청산 후 매매 중지**, 주문 1건 최대 금액(`MAX_ORDER_USD`) 하드 리밋.

## 설치
```bash
python3 -m venv .venv && source .venv/bin/activate   # 윈도우: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env     # 값 채우기 (.env 는 git 에 올라가지 않음)
```

## 1단계: 백테스트
```bash
python3 backtest.py                         # .env 의 SYMBOLS, 야후 5분봉 최근 60일
python3 backtest.py --symbols TSLA NVDA --rr 1.5 --or-minutes 30
python3 backtest.py --csv TSLA=data/tsla.csv  # 직접 구한 분봉 CSV
```
결과는 `results/trades.csv`에 저장돼요. 승률, 손익비(PF), MDD를 보고 종목과 파라미터를 고르세요.
**PF가 1.2 이상이고 거래수가 충분할 때** 다음 단계로 가는 걸 권장합니다.

## 2단계: 모의매매 (가상 계좌)
`.env`에 `BROKER=paper`로 두고
```bash
python3 run.py
```
미장 정규장(한국시간 23:30~06:00, 서머타임 22:30~05:00)에만 매매하고, 그 외 시간에는 대기합니다. 로그는 `logs/trader.log`에 남아요.

## 3단계: 토스증권 연결
공식 문서: https://developers.tossinvest.com/ (API 주소 `https://openapi.tossinvest.com`)

1. **토스증권 WTS(웹) → 설정 → Open API**에서 키를 발급받고, **허용 IP**에 봇을 돌릴 PC의 공인 IP를 등록합니다.
   등록하지 않으면 403 오류가 나요. 공인 IP는 https://ifconfig.me 에서 확인할 수 있어요. 집 인터넷은 IP가 바뀔 수 있으니, 갑자기 403이 나면 IP부터 다시 확인하세요.
2. `.env`를 이렇게 채웁니다.
   ```
   BROKER=toss
   LIVE_TRADING=false
   TOSS_CLIENT_ID=...       # Client Id (복사 버튼으로 복사)
   TOSS_CLIENT_SECRET=...   # Client Secret
   TOSS_ACCOUNT_NO=         # 비우면 첫 번째 종합매매 계좌 사용
   ```
3. 연결을 점검합니다. 조회만 하고 주문은 하지 않아요.
   ```bash
   python3 -m trader.toss_check
   ```
4. 토스 과거 분봉으로 백테스트해 봅니다.
   ```bash
   python3 backtest.py --source toss --days 20
   ```
5. `python3 run.py`로 **드라이런**: 시세와 계좌는 실제 토스 데이터로 보고, 주문은 로그에만 남아요.
6. 며칠 확인한 뒤 `LIVE_TRADING=true`, `MAX_ORDER_USD`는 작게 설정합니다. 실행하면 `YES` 확인을 받아요.

**토스 연동 특징**
- 토큰은 클라이언트당 1개만 유효해서, 새로 발급하면 이전 토큰이 바로 끊겨요. 그래서 봇은 토큰을 `state/toss_token.json`에 저장해 두고 재사용합니다. **같은 키를 다른 프로그램(ChatGPT 연동 등)에서 동시에 쓰면 서로 토큰이 끊기니** 주의하세요.
- 분봉은 토스가 1분봉만 주기 때문에, 봇이 받아서 5분봉으로 합칩니다.
- 휴장일과 조기 폐장(추수감사절 다음 날 등)은 토스 장 운영 API로 확인해서 청산 시각을 자동으로 앞당겨요.
- 주문은 시장가, 정수 주 단위예요. 주문마다 `clientOrderId`를 붙여서 네트워크 재시도 때 중복 주문을 막고, 체결될 때까지 확인한 뒤 실제 체결가를 기준으로 기록해요.
- 토스 Open API에는 모의투자 서버가 없어요. 그래서 2단계 모의매매와 5번 드라이런이 그 역할을 대신합니다.

## 구조
```
run.py               실시간 실행
backtest.py          백테스트 실행
trader/
  strategy.py        ORB 전략 (진입/청산 규칙, 백테스트·실매매 공용)
  risk.py            수량 계산, 일일 손실 한도
  engine.py          실시간 루프 (상태 저장: state/engine_state.json)
  backtest.py        백테스트 엔진 (다음 봉 시가 체결, 수수료·슬리피지 반영)
  data.py            야후 분봉 / CSV 로더
  notify.py          텔레그램 알림(선택)
  broker/
    base.py          브로커 인터페이스
    paper.py         가상 계좌
    toss.py          토스증권 Open API 어댑터
tests/               pytest
```

## 알아둘 점
- `BROKER=toss`면 시세도 자동으로 토스에서 받아요(`DATA_SOURCE=auto`). 야후 분봉은 지연될 수 있어서 모의매매용이에요.
- 손절과 익절은 프로그램이 가격을 감시하다가 시장가로 주문하는 방식이에요. **PC나 서버가 꺼지면 손절이 안 됩니다.** 클라우드 서버에서 돌리는 걸 권장해요.
- 모의매매(paper)에서는 미국 공휴일을 확인하지 않아요. 휴장일에는 시세가 없어서 진입하지 않습니다.
- 소수점 주문은 쓰지 않고 정수 주만 매매합니다.
