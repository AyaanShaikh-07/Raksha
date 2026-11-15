
import time
import os
import json
import urllib.request

url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"

payload = {
    "contents": [{
        "parts": [{
            "text": "ನಾನು ಮನೆಯ ಹೊರಗೆ ವಿಚಿತ್ರ ಶಬ್ದ ಕೇಳಿ ಭಯಗೊಂಡಿದ್ದೇನೆ. ಸಹಜವಾದ ಕನ್ನಡದಲ್ಲಿ ಕೇವಲ ಎರಡು ಚಿಕ್ಕ ವಾಕ್ಯಗಳಲ್ಲಿ ಸಹಾನುಭೂತಿ ವ್ಯಕ್ತಪಡಿಸಿ ಮತ್ತು ನಾನು ಮನೆಯೊಳಗೆ ಸುರಕ್ಷಿತವಾಗಿದ್ದೇನೆಯೇ ಎಂದು ಕೇಳಿ. ಯಾವುದೇ ಸಲಹೆ, ಸೂಚನೆ ಅಥವಾ ತುರ್ತು ಸೇವೆಗಳ ಬಗ್ಗೆ ಹೇಳಬೇಡಿ."
        }]
    }],
    "generationConfig": {
        "temperature": 0.2,
        "maxOutputTokens": 160
    }
}

req = urllib.request.Request(
    url,
    data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    headers={
        "Content-Type": "application/json; charset=utf-8",
        "x-goog-api-key": os.environ["GEMINI_API_KEY"]
    },
    method="POST"
)

try:
    start_time = time.perf_counter()

    with urllib.request.urlopen(req, timeout=90) as response:
        raw = response.read()

    elapsed = time.perf_counter() - start_time
    print("API latency:", round(elapsed, 3), "seconds")

    data = json.loads(raw.decode("utf-8"))

    text = data["candidates"][0]["content"]["parts"][0]["text"]

    with open("gemini_python_reply.txt", "w", encoding="utf-8") as f:
        f.write(text)

    print("Response length:", len(text))
    print("Response:", text)
    print("Saved as gemini_python_reply.txt")

except Exception as e:
    print(type(e).__name__, str(e))
