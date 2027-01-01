#!/bin/bash
# 맥에서 안드로이드 에뮬레이터로 실행해 보기:  bash app/scripts/mac-emu.sh
set -e
cd "$(dirname "$0")/.."
echo "▶ 준비 중 (npm install, sync)…"
npm install --silent
npm run sync >/dev/null
if [ ! -f android/local.properties ]; then
  for d in "$ANDROID_HOME" "$HOME/Library/Android/sdk" /opt/homebrew/share/android-commandlinetools /usr/local/share/android-commandlinetools; do
    if [ -n "$d" ] && [ -d "$d/platforms" ]; then echo "sdk.dir=$d" > android/local.properties; break; fi
  done
  [ -f android/local.properties ] || { echo "❌ 안드로이드 SDK를 못 찾았어요"; exit 1; }
fi
SDK=$(grep '^sdk.dir=' android/local.properties | cut -d= -f2-)
ADB="$SDK/platform-tools/adb"; EMU="$SDK/emulator/emulator"
[ -x "$ADB" ] || { echo "❌ adb가 없어요: $ADB"; exit 1; }

echo "▶ 설치용 APK 빌드 중…"
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
rm -f android/app/build/outputs/apk/release/app-release.apk
(cd android && ./gradlew assembleRelease -q)
APK=android/app/build/outputs/apk/release/app-release.apk
[ -f "$APK" ] || { echo "❌ APK가 안 만들어졌어요 (서명 설정 확인 필요)"; exit 1; }
if [ "$(shasum ../game/index.html | cut -c1-40)" = "$(unzip -p "$APK" assets/public/index.html | shasum | cut -c1-40)" ]; then
  echo "  ✔ 최신 게임이 들어 있어요 ($(git log -1 --format='%h %cd' --date=format:'%m/%d %H:%M'))"
else echo "❌ APK 안의 게임이 최신이 아니에요"; exit 1; fi

if ! "$ADB" devices | grep -qw device$; then
  [ -x "$EMU" ] || { echo "❌ 에뮬레이터 프로그램이 없어요. Android Studio → Device Manager에서 에뮬레이터를 켠 뒤 다시 실행하세요."; exit 1; }
  AVD=$("$EMU" -list-avds 2>/dev/null | head -1)
  [ -n "$AVD" ] || { echo "❌ 만들어 둔 에뮬레이터가 없어요. Android Studio → Device Manager에서 하나 만든 뒤 다시 실행하세요."; exit 1; }
  echo "▶ 에뮬레이터 켜는 중 ($AVD)… 1~2분 걸릴 수 있어요"
  nohup "$EMU" -avd "$AVD" >/dev/null 2>&1 &
  "$ADB" wait-for-device
  for i in $(seq 120); do [ "$("$ADB" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break; sleep 2; done
fi

echo "▶ 설치 중…"
if ! "$ADB" install -r "$APK" >/tmp/tg-install.log 2>&1; then
  # 플레이 스토어에서 받은 버전은 서명이 달라서 지우고 다시 설치
  "$ADB" uninstall com.toegeunbaksal.app >/dev/null 2>&1 || true
  "$ADB" install "$APK" >/tmp/tg-install.log 2>&1 || { cat /tmp/tg-install.log; echo "❌ 설치 실패"; exit 1; }
fi
"$ADB" shell monkey -p com.toegeunbaksal.app -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
echo "✅ 에뮬레이터에서 퇴근 박살을 실행했어요 (버전 $(grep -o 'versionName "[^"]*"' android/app/build.gradle | cut -d'"' -f2))"
