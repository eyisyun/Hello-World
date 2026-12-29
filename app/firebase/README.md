# Firebase 설정 (랭킹 · 도전장 · 실시간 대전 · 동료)

앱에서는 Claude 아티팩트 대신 Firebase가 서버 역할을 합니다.

| 게임 기능 | Firebase |
|---|---|
| 랭킹(이번 주/역대), 주간 보상 | Cloud Firestore `rank/{uid}` |
| 도전장 | Cloud Firestore `duel/{uid}` |
| 동료 목록 | Cloud Firestore `data/users/{uid}/lists/fav` (본인만) |
| 접속자 · 실시간 대전 · 업무 폭탄 · 이모티콘 | Realtime Database `rooms/...` |
| 계정 | Firebase 익명 로그인 (기기마다 자동 생성) |

## 1. 프로젝트 만들기 (한 번)
1. https://console.firebase.google.com 에서 **프로젝트 추가**
2. **Authentication** > 시작하기 > 로그인 방법 > **익명** 사용 설정
3. **Firestore Database** > 데이터베이스 만들기 > 위치 `asia-northeast3 (서울)` > **프로덕션 모드**
4. **Realtime Database** > 데이터베이스 만들기 > 위치 `asia-southeast1 (싱가포르)` > **잠금 모드**
5. 프로젝트 설정(톱니바퀴) > 내 앱 > **웹 앱(</>) 추가** > 표시되는 `firebaseConfig` 값을 복사
6. `app/fb-config.js` 를 열어 `window.TG_FB_CONFIG = { firebase: { ...복사한 값... } };` 로 바꾸기
   - `databaseURL` 이 꼭 들어 있어야 합니다 (Realtime Database를 만든 뒤 복사하면 들어 있어요)
   - 이 값들은 비밀번호가 아니어서 앱에 들어가도 괜찮습니다. 데이터 보호는 아래 보안 규칙이 합니다.

## 2. 보안 규칙과 색인 올리기
```bash
npm install -g firebase-tools
firebase login
cd app/firebase
# .firebaserc 의 YOUR-FIREBASE-PROJECT-ID 를 내 프로젝트 ID로 바꾼 뒤
firebase deploy --only firestore,database
```
- `firestore.rules`: 로그인한 사람만 읽기, **내 문서만 쓰기**, 저장 필드·점수 범위·닉네임 길이 제한
- `database.rules.json`: 남인 척 접속·남의 메시지 수정/삭제 금지, 메시지 종류 제한(inv/acc/dec/bomb/emo)
- `firestore.indexes.json`: 이번 주 랭킹 정렬용 색인 (올리고 몇 분 뒤부터 동작)

## 3. 앱에 반영
```bash
cd app
npm run sync     # fb-config.js 와 어댑터가 www/fb/ 로 들어갑니다
```

## 무료 요금제(Spark)에서 알아둘 점
- Realtime Database **동시 접속 100명**까지. 사람이 늘면 Blaze(종량제)로 올리세요.
- Firestore 하루 읽기 5만 / 쓰기 2만 회 무료.
- 계정은 **기기별 익명 계정**이라, 앱을 지우고 다시 깔거나 기기를 바꾸면 랭킹·동료가 새 계정으로 시작합니다.
  여러 기기에서 같은 계정을 쓰려면 구글/애플 로그인 연결이 필요합니다(다음 단계).

## 로컬에서 테스트하기 (선택)
Java 25 이상이 필요합니다.
```bash
cd app/firebase
firebase emulators:start --project demo-toegeun --only auth,firestore,database
node tests/rules.test.mjs     # 다른 터미널에서: 보안 규칙 21가지 검사
```
`app/fb-config.js` 에 `emulator: { host: "127.0.0.1" }` 를 넣으면 앱이 에뮬레이터로 접속합니다(출시 빌드에는 넣지 마세요).

## 구조
- `app/src/fb.js`: Firebase 어댑터. 게임이 쓰던 서버 API(db / room / user)를 그대로 흉내 내서, 게임 코드는 바꾸지 않습니다.
- `game/index.html`: Claude 아티팩트 안이면 Claude 기능, 아니면 `fb/config.js` → `fb/fb.js` 를 불러 Firebase에 접속합니다.
  - 설정이 비어 있으면 "곧 열려요", 접속 실패면 "서버에 연결하지 못했어요"가 표시되고, 게임은 그대로 할 수 있습니다.
