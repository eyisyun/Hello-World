# 퇴근 박살 앱 (Capacitor)

`game/index.html`(게임 원본)을 안드로이드/iOS 앱으로 감싼 프로젝트입니다.
게임을 고칠 때는 **항상 `game/index.html`만** 고치고, 아래 `sync`로 앱에 반영합니다.

- 앱 ID: `com.toegeunbaksal.app` (스토어에 올린 뒤에는 바꿀 수 없으니, 바꾸려면 첫 출시 전에 `capacitor.config.json`, `android/app/build.gradle`, iOS 프로젝트의 Bundle Identifier를 함께 바꾸세요)
- 앱 이름: 퇴근 박살 / 세로 화면 고정

## 준비물
- Node.js **24 이상** (Capacitor 9 요구 사항)
- 안드로이드: Android Studio (최신), JDK 21
- iOS: Mac + Xcode (최신), Apple 개발자 계정

## Firebase 연결
먼저 `firebase/README.md` 대로 Firebase 프로젝트를 만들고 `fb-config.js` 에 값을 넣으세요.

## 처음 한 번
```bash
cd app
npm install
```

## 게임을 고친 뒤 앱에 반영하기
```bash
npm run sync        # game/index.html → www 복사 + 안드로이드/iOS에 반영
```

## 실행 / 빌드
```bash
npm run android     # sync 후 Android Studio 열기 → ▶ 실행, 또는 Build > Generate Signed App Bundle
npm run ios         # sync 후 Xcode 열기 → 팀(Signing) 선택 후 ▶ 실행, 또는 Product > Archive
```

### 구글 플레이 출시용 파일(.aab)
**① 업로드 키 만들기 (처음 한 번, 내 PC에서)**
`app/android` 폴더에서 아래를 실행하고, 묻는 비밀번호와 이름을 입력하세요. (keytool은 Android Studio에 들어 있는 Java에 포함)
```bash
keytool -genkeypair -v -keystore upload-key.jks -alias upload -keyalg RSA -keysize 2048 -validity 10000
```
- 만들어진 `upload-key.jks` 와 비밀번호는 **USB·클라우드 등 두 곳 이상에 백업**하세요. 잃어버리면 플레이 콘솔에서 키 재설정 절차를 밟아야 합니다.
- 이 파일과 비밀번호는 git에 올라가지 않게 막혀 있습니다(`*.jks`, `keystore.properties`).

**② 서명 정보 적기**
`android/keystore.properties.example` 을 `android/keystore.properties` 로 복사하고 비밀번호를 채우세요.

**③ 빌드**
```bash
npm run sync
cd android && ./gradlew bundleRelease     # 윈도우는 gradlew.bat bundleRelease
```
→ `android/app/build/outputs/bundle/release/app-release.aab` 를 플레이 콘솔에 올립니다.
- 플레이 콘솔이 **Play 앱 서명**을 켜라고 하면 그대로 켜세요(구글이 최종 서명 키를 보관, 업로드 키는 위에서 만든 것).
- 버전을 올릴 때는 `android/app/build.gradle`의 `versionCode`(1씩 증가)와 `versionName`을 바꾸세요.

### 앱스토어 출시용
1. Xcode에서 `App` 타깃 > Signing & Capabilities에서 팀 선택
2. 버전은 General 탭의 Version / Build를 올리기
3. **Product > Archive** → Organizer에서 App Store Connect로 업로드

## 앱에서만 동작하는 것 (game/index.html 안에 들어 있음)
- 안드로이드 **뒤로 가기 버튼**: 창 닫기 → 게임 중이면 일시정지 → 메인에서 두 번 누르면 종료
- 앱이 **백그라운드로 가면 자동 일시정지**, 음악 정지, 저장
- **진동**: 안드로이드는 진동, 아이폰은 햅틱(탭 느낌)
- **결과 카드 공유/저장**: 시스템 공유 창으로 (사진 저장 포함)
- **저장 데이터 백업**: 웹 저장소가 지워져도 앱 저장소에서 자동 복구
- 노치/홈 바 영역을 피해서 화면 배치 (safe area)
- 랭킹, 도전장, 실시간 대전, 동료, 주간 보상: **Firebase**로 동작 (설정 방법: `firebase/README.md`)
  - `fb-config.js` 가 비어 있으면 랭킹·대전 화면에 "곧 열려요" 안내

## 아직 안 된 것
- 여러 기기에서 같은 계정 쓰기 (구글/애플 로그인 연결)
- 광고(AdMob), 인앱 결제

## 아이콘 / 시작 화면
- 안드로이드: `android/app/src/main/res/mipmap-*` (적응형 아이콘 포함), `drawable*/splash.png`
- iOS: `ios/App/App/Assets.xcassets/AppIcon.appiconset`, `Splash.imageset`
