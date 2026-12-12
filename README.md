# rmlint-overlay

Русский | [English](README.en.md)

Независимый оверлей Gentoo для [rmlint](https://github.com/sahib/rmlint),
консольной утилиты поиска дубликатов файлов и других проблем в файловой системе.
На этапе 1 применяется ручная упаковка по [Gentoo Overlay Standard v0.5](https://github.com/vovanbl411/gentoo-overlay-standard/blob/5a471980b05a351bf57b7b60e6ebf0b2a8aa46c8/STANDARD.md).
Релизная автоматизация отложена до этапа 2; стандарт пока внедрён не полностью.

## Подключение и установка

Владелец выполняет следующие команды из рабочей копии оверлея в оболочке с
правами на изменение `/etc/portage` и установку пакетов. Команды создают запись
локального репозитория (если запись уже есть, остановитесь), добавляют rmlint в
`65-terminal-cli` и разрешают `~amd64` только для этого пакета из этого оверлея:

```sh
repo=$(pwd -P)
test "$(cat "$repo/profiles/repo_name")" = rmlint-overlay &&
test ! -e /etc/portage/repos.conf/rmlint-overlay.conf &&
printf '[rmlint-overlay]\nlocation = %s\nauto-sync = no\n' "$repo" \
  > /etc/portage/repos.conf/rmlint-overlay.conf &&
{ grep -qxF 'app-misc/rmlint::rmlint-overlay ~amd64' /etc/portage/package.accept_keywords/65-terminal-cli ||
  printf '%s\n' 'app-misc/rmlint::rmlint-overlay ~amd64' >> /etc/portage/package.accept_keywords/65-terminal-cli; } &&
{ grep -qxF 'app-misc/rmlint' /etc/portage/sets/65-terminal-cli ||
  printf '%s\n' 'app-misc/rmlint' >> /etc/portage/sets/65-terminal-cli; }
```

Только после успешного подключения проверьте план и установите один пакет.
Команды сохраняют настроенный режим binhost с переходом на сборку из исходников;
`--oneshot` не добавляет атом в world. Пакет остаётся в наборе `65-terminal-cli`.

```sh
emerge --pretend --verbose --oneshot app-misc/rmlint::rmlint-overlay
emerge --ask --verbose --oneshot app-misc/rmlint::rmlint-overlay
```

## Настройка CLI

`~amd64`, без USE-флагов пакета. Включены CLI, man-страница, переводы,
вывод и повторная обработка JSON, а также функции Linux из upstream: FIEMAP,
xattrs, определение точек монтирования и Btrfs там, где они поддерживаются.
Shredder и его графические зависимости не включены. Параметры типов поиска и
форматов вывода перечислены в `man rmlint`. Диагностическое сканирование может
записывать только JSON вне сканируемого дерева:

```sh
report=$(mktemp /tmp/rmlint-report.XXXXXX) &&
rmlint --types=duplicates,badlinks,emptydirs -o "json:$report" /path/to/scan
```

Проверьте результаты перед дальнейшими действиями. При диагностике не запускайте
сгенерированные скрипты очистки и не запрашивайте запись или сброс xattrs.

## Источники и ручное обновление

Допускаются только стабильные релизы с [официальной страницы](https://github.com/sahib/rmlint/releases).
[v2.11.0](https://github.com/sahib/rmlint/releases/tag/v2.11.0) указывает на
`fd20430ef830eab25b5726df8498a04d9a4b804f`. GitHub сообщает о действительной
подписи аннотированного тега. Ebuild закрепляет архив коммита с GitHub;
идентификатор коммита и извлечённое содержимое сверены с архивом тега.
Manifest фиксирует байты архива коммита, а не архива тега с другим именем.

При обновлении убедитесь, что официальный релиз не черновик и не предварительный
релиз, проверьте происхождение тега по данным upstream, получите полный SHA
коммита и сверьте архив с тегом и версией внутри архива. При расхождении
остановитесь. Обновите версионный ebuild, при необходимости зависимости и
лицензии, и оба README. Сохраните последнюю проверенную версию в Git для отката.
Из корня оверлея запустите `pkgdev manifest -d /path/to/verified-distfiles` с
проверенными архивами для оставленных ebuild и проверьте изменения Manifest.

## Проверка и откат

Выполните `pkgcheck scan --repo "$PWD" --exit warning`, `git diff --check`
(проверьте также новые файлы) и предварительный расчёт Portage из раздела выше.
Соберите пакет в изолированной среде Gentoo с необходимыми зависимостями и
проверьте образ установки. Проверьте `rmlint --version`, отсутствие файлов GUI
в образе и JSON-отчёт для временного набора с парой дубликатов, битой символьной
ссылкой и пустым каталогом. Убедитесь, что содержимое, ссылки и метаданные не
изменились, кроме возможного обновления времени доступа при чтении. Ebuild не
запускает набор pytest upstream: для него нужны дополнительные инструменты.

Для отката восстановите последнюю проверенную ревизию оверлея в отдельной
рабочей копии, укажите её Portage и установите предыдущую версию командой
`emerge --ask --oneshot '=app-misc/rmlint-<previous-version>::rmlint-overlay'`
(подставьте фактическую версию). Для первого релиза предыдущей версии нет:
уберите записи rmlint из набора и разрешённых ключевых слов, затем проверьте и
выполните `emerge --ask --depclean app-misc/rmlint`. Удаляйте запись репозитория
только если он больше никому не нужен.
