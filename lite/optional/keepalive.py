#@title 可选 · 手机静音保活（启动③前运行，若未自动播放请点 ▶）
import io, wave, base64
from IPython.display import HTML, display

buf = io.BytesIO()
with wave.open(buf, 'wb') as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(8000)
    wf.writeframes(b'\x00\x00' * 8000)

b64 = base64.b64encode(buf.getvalue()).decode()
display(HTML(f'<audio controls autoplay loop src="data:audio/wav;base64,{b64}"></audio>'))
