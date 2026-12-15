import QtQuick
import Theme

// おすすめ度の文字（S〜F）。パワプロの能力ランクの色の、太い文字だけ（縁取り・影・地の四角なし。R37、本人指示）。
Text {
    property string grade: ""
    text: grade
    color: Theme.gradeColor(grade)
    font.family: Theme.fontSans
    font.pixelSize: Theme.bodyStrong
    font.weight: Theme.weightStrong
}
