ИСПРАВЛЕНИЕ ПОИСКА GITHUB

1. Открой GitHub: rtcwenjoyer/RealRTCW-Online-PK3-Analyzer
2. Открой app.py → Edit (карандаш).
3. Замени всё содержимое app.py содержимым app.py из этого архива.
4. Commit changes в main.
5. Дождись нового Deploy на Render.
6. Повтори поиск RealRTCW.

Теперь поиск:
- не скрывает ошибки GitHub API;
- отдельно проверяет wolfetplayer/RealRTCW;
- показывает HTTP-код и сообщение API, если GitHub ограничил запросы.

Если появится HTTP 403 или сообщение rate limit, это ограничение GitHub API, а не отсутствие PK3.
