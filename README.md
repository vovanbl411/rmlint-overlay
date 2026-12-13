# rmlint-overlay

Русский | [English](README.en.md)

Независимый оверлей Gentoo для [rmlint](https://github.com/sahib/rmlint),
консольной утилиты поиска дубликатов файлов и других проблем в файловой системе.

## Пакеты

<!-- rmlint-versions:start -->
| Пакет | Назначение |
| --- | --- |
| `app-misc/rmlint-2.11.0` | Текущий стабильный релиз |
<!-- rmlint-versions:end -->

В `main` хранятся текущий и предыдущий стабильные релизы. Только начальная
версия 2.11.0 может оставаться единственной. Live-ebuild и пакета GUI нет.

## Подключение оверлея

Нужен основной репозиторий Gentoo. С правами на управление Portage создайте
`/etc/portage/repos.conf/rmlint-overlay.conf`, если репозиторий ещё не настроен.
Первая синхронизация клонирует его, последующие обновляют.

```ini
[rmlint-overlay]
location = /var/db/repos/rmlint-overlay
sync-type = git
sync-uri = https://github.com/vovanbl411/rmlint-overlay.git
auto-sync = yes
```

```sh
emaint sync -r rmlint-overlay
```

## Установка и USE-флаги

Добавьте следующую строку в `package.accept_keywords`. Просмотрите план,
проверьте версию и репозиторий, затем подтвердите установку. Это добавит rmlint в world.

```text
app-misc/rmlint::rmlint-overlay ~amd64
```

```sh
emerge --pretend --verbose app-misc/rmlint::rmlint-overlay
emerge --ask app-misc/rmlint::rmlint-overlay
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

## Обновление и откат

Повторите синхронизацию и проверьте план установки перед обновлением. Для отката
подставьте предыдущую версию из таблицы; `--oneshot` не меняет world.

```sh
emerge --ask --oneshot '=app-misc/rmlint-<previous-version>::rmlint-overlay'
```

Если предыдущей версии нет, восстановите проверенную копию оверлея или после
удаления записи из world рассмотрите удаление через `emerge --ask --depclean app-misc/rmlint`.

## Проверка и сопровождение

Допускаются только [официальные стабильные релизы](https://github.com/sahib/rmlint/releases)
с проверенной подписью аннотированного тега. Ebuild закрепляет полный SHA коммита;
Manifest фиксирует архив коммита, а не иначе названный архив тега.
При ручном обновлении соблюдайте те же [проверки источников и ротации](docs/AUTOMATION.md)
и [правила CI, изолированной проверки CLI и восстановления](docs/CI_AND_SECURITY.md).
