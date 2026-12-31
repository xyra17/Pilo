#!/bin/zsh
set -eu
cd "${0:A:h:h}"
if ! xcrun -f swiftc >/dev/null 2>&1; then
    print -u2 '未找到 Swift 编译器。可使用 xcode-select --install 安装命令行工具。'
    exit 1
fi
mkdir -p build
if [[ ! -x build/PiloCompanion || desktop/Companion.swift -nt build/PiloCompanion ]]; then
    swiftc -O desktop/Companion.swift -o build/PiloCompanion
fi
if [[ ! -x build/pilo-vision || desktop/VisionText.swift -nt build/pilo-vision ]]; then
    swiftc -O desktop/VisionText.swift -o build/pilo-vision
fi
if [[ ! -x build/pilo-calendar || desktop/Calendar.swift -nt build/pilo-calendar || desktop/CalendarInfo.plist -nt build/pilo-calendar ]]; then
    swiftc -O -parse-as-library desktop/Calendar.swift -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker desktop/CalendarInfo.plist -o build/pilo-calendar
    codesign --force --sign - --identifier local.pilo.calendar build/pilo-calendar
fi
[[ "${1:-}" == "--helpers" ]] && exit 0
if [[ ! -s build/Pilo.icns || desktop/AppIcon.swift -nt build/Pilo.icns || web/public/art/pilo-ink.webp -nt build/Pilo.icns ]]; then
    swift desktop/AppIcon.swift web/public/art/pilo-ink.webp build/Pilo.iconset
    iconutil -c icns build/Pilo.iconset -o build/Pilo.icns
fi
[[ "${1:-}" == "--resources" ]] && exit 0
mkdir -p Pilo.app/Contents/{MacOS,Resources}
cp desktop/Info.plist Pilo.app/Contents/Info.plist
cp build/Pilo.icns Pilo.app/Contents/Resources/Pilo.icns
swiftc -O desktop/Launcher.swift -o Pilo.app/Contents/MacOS/Pilo
codesign --force --sign - --identifier local.pilo.standalone.dev Pilo.app
codesign --verify --strict Pilo.app
print '已构建 Pilo.app。请将它留在项目目录。'
