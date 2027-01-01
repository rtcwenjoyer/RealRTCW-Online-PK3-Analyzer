RealRTCW PK3 Analyzer — исправленная версия

Установка на Render:
1. Открой GitHub-репозиторий rtcwenjoyer/RealRTCW-Online-PK3-Analyzer.
2. Открой app.py → Edit (карандаш).
3. Удали старое содержимое app.py и вставь содержимое нового app.py из этого архива.
4. Commit changes в ветку main.
5. Render обычно начнёт автоматический deploy. Если нет — Manual Deploy → Deploy latest commit.
6. Открой https://realrtcw-pk3-analyzer.onrender.com/

В этой версии:
- поиск по нескольким запросам (RealRTCW, RTCW, Wolfenstein);
- обход папок через GitHub Contents API, чтобы не получать гигантский JSON одного дерева;
- поиск до 12 найденных репозиториев, до 100 папок в каждом;
- устранение повторов;
- анализ ZIP/PK3 по HTTPS.

Важно:
- Поиск ограничен лимитами GitHub API и не гарантирует обнаружение всех файлов.
- Для публичного сайта стоит добавить rate limiting и защиту от злоупотреблений.
