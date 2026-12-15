# stock-signal

미국주식(미장)과 한국주식(국장)에서 매수, 매도 조건이 맞으면 폰으로 알려 주는 앱입니다.
주문 기능은 없습니다. 증권 계좌에 연결하지 않고, 알림만 보냅니다.

신호는 과거 데이터로 만든 규칙일 뿐이며 수익을 보장하지 않습니다.

## 무엇을 보나

| 항목 | 미장 | 국장 |
|---|---|---|
| 대상 | S&P 500 구성 종목 (위키백과 목록) | 코스피 시가총액 상위 200 보통주 (네이버 금융, 우선주와 스팩 제외) |
| 시세 | Yahoo Finance 일봉 (yfinance, 키 없음) | 네이버 금융 일봉 (로그인 없음) |
| 시장 필터 기준 | SPY | KODEX 200 (069500) |
| 판단 시점 | 뉴욕 장 마감 후 (한국 시간 아침) | 장 마감 후 16:10 |
| 비용 가정 | 매수 0.1%, 매도 0.1% | 매수 0.115%, 매도 0.315% (거래세 0.2% 포함) |

일봉을 쓰는 이유: 무료로 받을 수 있는 분봉 과거 데이터는 최근 60일 정도라 백테스트가 의미가 없습니다.
일봉은 15년 넘게 받을 수 있어서 신호마다 근거 있는 승률을 붙일 수 있습니다.

## 전략

두 전략 모두 매수 신호는 시장 기준 ETF가 200일선 위일 때만 냅니다(하락장 회피).

1. 추세 돌파 (`breakout`)
   - 매수: 종가가 200일선 위이고 직전 55일 최고 종가를 넘음
   - 매도: 종가가 직전 20일 최저 종가 아래로 내려옴
   - 승률은 낮고 한 번 크게 먹는 구조. 보유가 길다
2. 눌림목 반등 (`pullback`)
   - 매수: 종가가 200일선 위이고 RSI(2)가 10 아래
   - 매도: 종가가 5일선 위로 회복하거나 10거래일이 지남
   - 승률은 높고 한 번 수익은 작은 구조. 보유가 짧다

매수 알림은 백테스트 계좌와 같은 규칙으로, 전략마다 빈 자리(기본 10종목)만큼만 점수 높은 순으로 보냅니다.
신호가 없는 날에도 시장마다 "신호 없음" 알림을 하나 보내서, 실행이 빠진 날과 구분할 수 있습니다. 끄려면 SIGNAL_NOTIFY_QUIET=0.
추세 돌파는 6개월 수익률이 높은 순, 눌림목 반등은 RSI(2)가 낮은 순입니다.

매도 신호는 앱이 보낸 매수 신호를 따라 샀다고 가정한 가상 보유(`data/state_*.json`)에 대해 나옵니다.

새 전략은 `signalapp/strategies.py`에서 `Strategy`를 상속해 `default_strategies()`에 넣으면 됩니다.

## 백테스트 규칙

- 신호는 그날 종가로 판단하고, 체결은 다음 거래일 시가로 가정합니다.
- 종목별 통계: 그 종목에서 나온 모든 신호의 승률, 평균 수익, 같은 기간 그냥 들고 있었을 때 수익.
- 계좌 통계: 동시 보유 최대 10종목, 종목당 자산의 1/10. 같은 날 신호가 넘치면 점수 높은 것부터.
  연수익(CAGR)과 최대 낙폭(MDD)을 기준 ETF 보유와 비교합니다.
- 한계: 현재 구성 종목으로 과거를 돌리기 때문에 상장폐지되거나 지수에서 빠진 종목이 빠져 있어
  결과가 실제보다 좋게 나옵니다(생존 편향). 무료 데이터라 가끔 빠지거나 틀린 값이 있을 수 있습니다.

## 알림 받기

기본은 ntfy입니다. 계정이 필요 없습니다.

1. 폰에 ntfy 앱 설치 (Android, iOS)
2. 앱에서 추측하기 어려운 토픽 이름으로 구독 (예: `my-signal-7h2k9q4x`)
3. `.env`에 `SIGNAL_NOTIFIER=ntfy`, `SIGNAL_NTFY_TOPIC=그 이름`

텔레그램을 쓰려면 BotFather로 봇을 만들어 토큰을 받고 `SIGNAL_NOTIFIER=telegram`과 토큰, chat_id를 넣습니다.

알림 예:

```
[매수] 삼성전자(005930) - 눌림목 반등
  근거: RSI(2) 6.3로 10 아래 급락, 200일선 61,250.00 위 상승 추세
  기준가: 2026-12-14 종가 63,400.00, 다음 장 시작 때 검토
  이 종목 과거: 14회, 승률 64%, 평균 +1.2%, 같은 기간 보유만 했으면 +85.0%
  전략 전체(2011~): 9,812회, 승률 61%, 평균 +0.6%, 계좌 연 +7.1% MDD -24.0% vs 지수 연 +6.0% MDD -38.0%

이 신호는 과거 데이터로 만든 규칙일 뿐이며 수익을 보장하지 않습니다. 매매 판단과 책임은 본인에게 있습니다.
```
(숫자는 형식 예시이며 실제 백테스트 결과가 아닙니다.)

## 실행

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # 토픽 등 채우기

python -m signalapp test-notify               # 폰에 알림이 오는지 확인
python -m signalapp backtest --market us      # 처음 한 번, 이후 주 1회
python -m signalapp backtest --market kr
python -m signalapp run --market kr --dry-run # 알림 없이 화면으로 확인
python -m signalapp run --market kr           # 실제 알림
```

`reports/us.html`, `reports/kr.html`에 백테스트 표와 수익 곡선, 현재 가상 보유가 정리됩니다.

같은 날짜를 두 번 돌리면 아무것도 하지 않습니다(휴장일도 자동으로 건너뜀).

## 테스트

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## 구조

```
signalapp/
  domain.py       도메인 모델 (Signal, Trade, Position, 통계)
  indicators.py   SMA, RSI, MDD, CAGR
  strategies.py   Strategy 추상 클래스와 전략 2개, 시장 필터
  backtest.py     종목별 거래 시뮬레이터, 계좌 시뮬레이터, 통계
  ports.py        PriceSource, UniverseSource, Notifier, StateStore, StatsStore 인터페이스
  adapters/       Yahoo, 네이버, 위키백과, ntfy, 텔레그램, JSON 저장소 구현
  markets.py      시장별 조합 (미장, 국장)
  services.py     BacktestService, SignalService
  message.py      알림 문구
  report.py       HTML 리포트
  cli.py          명령줄
```
