#!/bin/zsh
cd "$(dirname "$0")/frontend" || exit 1
npm install || exit 1
npm run dev
