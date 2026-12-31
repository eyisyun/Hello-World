#!/bin/bash
# 맥에서 App Store용 준비: 프로젝트 폴더 어디서든  bash app/scripts/mac-ios.sh
set -e
cd "$(dirname "$0")/.."
echo "▶ 준비 중 (npm install, sync)…"
npm install --silent
npm run sync
if [ "$(shasum ../game/index.html | cut -c1-40)" = "$(shasum ios/App/App/public/index.html | cut -c1-40)" ]; then echo "  ✔ 최신 게임이 들어 있어요 ($(git log -1 --format='%h %cd' --date=format:'%m/%d %H:%M'))"; else echo "❌ 게임 파일이 최신이 아니에요. 이 화면을 보내 주세요."; exit 1; fi
echo "  ✔ 버전: $(grep -m1 -o 'MARKETING_VERSION = [^;]*' ios/App/App.xcodeproj/project.pbxproj | cut -d' ' -f3) (빌드 $(grep -m1 -o 'CURRENT_PROJECT_VERSION = [0-9]*' ios/App/App.xcodeproj/project.pbxproj | cut -d' ' -f3))"
echo "✅ 준비 완료! Xcode를 엽니다. Product → Archive 로 올리세요."
open ios/App/App.xcodeproj
