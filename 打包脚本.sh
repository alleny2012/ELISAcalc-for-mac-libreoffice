#!/bin/bash
# 重新打包 ELISAcalc.oxt —— 修改 elisacalc_component.py 后运行本脚本
set -e
cd "$(dirname "$0")"
rm -f ../ELISAcalc.oxt
zip -r -X ../ELISAcalc.oxt META-INF description.xml description-zh.txt \
    description-en.txt Addons.xcu components.rdb elisacalc_component.py \
    -x "*.pyc"
echo "已生成 ../ELISAcalc.oxt"
echo "安装：/Applications/LibreOffice.app/Contents/MacOS/unopkg add ../ELISAcalc.oxt"
