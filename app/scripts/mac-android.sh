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
rm -f android/app/build/outputs/bundle/release/app-release.aab
(cd android && ./gradlew bundleRelease -q)
A=android/app/build/outputs/bundle/release/app-release.aab
echo "▶ 검사 중…"
OK=1
[ -f "$A" ] || { echo "❌ AAB 파일이 안 만들어졌어요"; exit 1; }
G=$(shasum ../game/index.html | cut -c1-40); B=$(unzip -p "$A" base/assets/public/index.html | shasum | cut -c1-40)
if [ "$G" = "$B" ]; then echo "  ✔ 최신 게임이 들어 있어요 ($(git log -1 --format='%h %cd' --date=format:'%m/%d %H:%M'))"; else echo "  ✖ 게임 파일이 최신이 아니에요"; OK=0; fi
if "$JAVA_HOME/bin/jarsigner" -verify "$A" 2>/dev/null | grep -q "jar verified"; then echo "  ✔ 업로드 키로 서명됐어요"; else echo "  ✖ 서명이 안 됐어요"; OK=0; fi
echo "  ✔ 버전: $(grep -o 'versionName "[^"]*"' android/app/build.gradle | cut -d'"' -f2) (versionCode $(grep -o 'versionCode [0-9]*' android/app/build.gradle | cut -d' ' -f2))"
[ $OK = 1 ] || { echo "❌ 위 ✖ 항목 때문에 올리면 안 돼요. 이 화면을 그대로 보내 주세요."; exit 1; }
echo "✅ 완료! 열린 폴더의 app-release.aab 를 플레이 콘솔에 올리세요."
open android/app/build/outputs/bundle/release
