#!/bin/bash
# 맥에서 안드로이드 출시 파일(AAB) 만들기: 프로젝트 폴더 어디서든  bash app/scripts/mac-android.sh
set -e
cd "$(dirname "$0")/.."
KP="$HOME/Documents/toegeun-keystore.properties"
if [ ! -f "$KP" ]; then
  printf 'storeFile=%s/Documents/toegeun-upload.jks\nstorePassword=여기에_비밀번호\nkeyAlias=upload\nkeyPassword=여기에_비밀번호\n' "$HOME" > "$KP"
  open -e "$KP"
  echo "👉 방금 열린 창에서 '여기에_비밀번호' 두 곳을 진짜 비밀번호로 바꾸고 ⌘S 저장한 뒤, 이 명령을 다시 실행하세요."
  exit 1
fi
if grep -q '여기에_비밀번호' "$KP"; then open -e "$KP"; echo "👉 비밀번호를 아직 안 넣었어요. 넣고 저장한 뒤 다시 실행하세요."; exit 1; fi
echo "▶ 준비 중 (npm install, sync)…"
npm install --silent
npm run sync
echo "▶ 빌드 중…"
if [ ! -f android/local.properties ]; then
  for d in "$ANDROID_HOME" "$HOME/Library/Android/sdk" /opt/homebrew/share/android-commandlinetools /usr/local/share/android-commandlinetools; do
    if [ -n "$d" ] && [ -d "$d/platforms" ]; then echo "sdk.dir=$d" > android/local.properties; echo "  (SDK: $d)"; break; fi
  done
  [ -f android/local.properties ] || { echo "❌ 안드로이드 SDK를 못 찾았어요"; exit 1; }
fi
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
cd android && ./gradlew bundleRelease -q
echo "✅ 완료! 열린 폴더의 app-release.aab 를 플레이 콘솔에 올리세요."
open app/build/outputs/bundle/release
