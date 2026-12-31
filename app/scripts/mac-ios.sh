#!/bin/bash
# 맥에서 App Store용 준비: 프로젝트 폴더 어디서든  bash app/scripts/mac-ios.sh
set -e
cd "$(dirname "$0")/.."
echo "▶ 준비 중 (npm install, sync)…"
npm install --silent
npm run sync
echo "✅ 준비 완료! Xcode를 엽니다. Product → Archive 로 올리세요."
open ios/App/App.xcodeproj
