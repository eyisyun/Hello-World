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

리스크 관리: 1회 최대 손실 계좌의 0.5%, 종목 비중 20%, **일일 손실 2% 시 전량 청산 후 매매 중지**, 주문 1건 최대 금액(`MAX_ORDER_USD`) 하드 리밋.

## 설치
```bash
python -m venv .venv && source .venv/bin/activate   # 윈도우: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env     # 값 채우기 (.env 는 git 에 올라가지 않음)
```

## 1단계: 백테스트
```bash
python backtest.py                         # .env 의 SYMBOLS, 야후 5분봉 최근 60일
python backtest.py --symbols TSLA NVDA --rr 1.5 --or-minutes 30
python backtest.py --csv TSLA=data/tsla.csv  # 직접 구한 분봉 CSV
```
결과는 `results/trades.csv`에 저장돼요. 승률, 손익비(PF), MDD를 보고 종목과 파라미터를 고르세요.
**PF가 1.2 이상이고 거래수가 충분할 때** 다음 단계로 가는 걸 권장합니다.

## 2단계: 모의매매 (가상 계좌)
`.env`에 `BROKER=paper`로 두고
```bash
python run.py
```
미장 정규장(한국시간 23:30~06:00, 서머타임 22:30~05:00)에만 매매하고, 그 외 시간에는 대기합니다. 로그는 `logs/trader.log`에 남아요.

## 3단계: 토스증권 연결
1. 토스증권 앱에서 Open API를 신청하고 키를 발급받습니다.
2. **`trader/broker/toss.py`의 `ENDPOINTS`와 응답 필드명을 공식 문서에 맞게 수정합니다.**
   (이 코드를 만든 환경에서는 토스 개발자 문서에 접속할 수 없었기 때문에 경로가 자리표시자예요. `TODO` 표시된 곳만 고치면 됩니다.)
3. `.env`에 `BROKER=toss`, `TOSS_*` 값을 채우고 `LIVE_TRADING=false`로 둡니다.
4. 조회 점검(주문은 하지 않음):
   ```bash
   python -m trader.toss_check
   ```
5. `python run.py`로 **드라이런**: 신호와 주문 내용이 로그에만 찍히고 실제 주문은 나가지 않아요.
6. 며칠 확인한 뒤 `LIVE_TRADING=true`, `MAX_ORDER_USD`는 작게 설정합니다. 실행하면 `YES` 확인을 받아요.

> 토스 Open API에는 모의투자 서버가 없다고 알려져 있어요. 그래서 2단계 모의매매와 5번 드라이런이 그 역할을 대신합니다.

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
    toss.py          토스증권 어댑터 (← 공식 문서 보고 맞출 부분)
tests/               pytest
```

## 알아둘 점
- 야후 분봉은 무료지만 지연될 수 있어요. 실매매에서는 `DATA_SOURCE=broker`(토스 시세)를 권장합니다.
- 손절과 익절은 프로그램이 가격을 감시하다가 시장가로 주문하는 방식이에요. **PC나 서버가 꺼지면 손절이 안 됩니다.** 클라우드 서버에서 돌리는 걸 권장해요.
- 미국 공휴일은 따로 체크하지 않아요. 휴장일에는 시세가 없어서 진입하지 않습니다.
- 소수점 주문은 쓰지 않고 정수 주만 매매합니다.
