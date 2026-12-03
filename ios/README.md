# BounceGirl (iOS)
Мини-игра: SwiftUI Canvas + пружинная физика + акселерометр. 30 секунд — набери очки, тряся телефон или таская персонажа.

Сборка (на Mac):
```
brew install xcodegen
cd ios && xcodegen && open BounceGirl.xcodeproj
```
Выбери свою команду в Signing и запусти на iPhone (акселерометр в симуляторе не работает — там тяни пальцем/мышью).

## Модели
Вкладка «Модели» — 3 бесплатные VRM-модели (`BounceGirl/Models`, лицензии в LICENSES.md), загружаются через GLTFKit2 (SPM, подтянется xcodegen'ом). Физика висит на костях `J_Sec_*_Bust1` — любая модель из VRoid Studio подойдёт: переименуй `.vrm` в `.glb`, положи в Models и добавь в список `models` в ModelView.swift.
