# 人脸语音（edge-tts，免 key）

- `edge_face_tts.py`：文本 → wav，微软 Edge 朗读接口（音色默认 zh-CN-XiaoxiaoNeural），缓存 `~/.cache/lite-face/edge/`。
  只能用本目录的 `.venv/bin/python` 跑（edge-tts 7.4.2 装在 `.venv`）。要联网，跟随 HTTPS_PROXY（Clash）。
- `face_lines.py`：从 `reports/face/robot_face.py` 抽固定台词。台词改了以后重新预热：
  `python3 face_lines.py | .venv/bin/python edge_face_tts.py --prewarm`
- 人脸接入：`robot_face.py --tts edge`（`start_face.sh` 默认带上），语音仍默认关：
  `FACE_VOICE=1 ../face/start_face.sh`，或运行中 `curl -X POST 127.0.0.1:8767/audio -d '{"speech": true}'`。
  edge 失败时只记错误（`GET /audio` 的 errors），不说话，不退回 eSpeak。
- `azure_tts.py`：Azure 官方接口备用实现（要 key），目前未接入。
