"""llama-server http istemcisi (OpenAI uyumlu /v1/chat/completions)"""
from dataclasses import dataclass
import json
import time

import requests

from .prompt import SISTEM_PROMPT
from .schema import KOMUT_SEMASI, SemaHatasi, dogrula


@dataclass
class LLMSonuc:
    adimlar: list = None  # dogrulanmis adim listesi (hata varsa None)
    ham: str = ''
    sure_ms: float = 0.0
    hata: str = ''

    @property
    def basarili(self):
        return self.adimlar is not None


def tekrar_dongusu_mu(adimlar):
    """kucuk modeller bazen ayni adimi tekrarlayip durur: "kalk, kalk, kalk, ..." """
    return any(adimlar[i] == adimlar[i + 1] == adimlar[i + 2] for i in range(len(adimlar) - 2))


def _json_ayikla(metin):
    """olasi <think></think> artigini ya da onekleri atlayip ilk json nesnesini alir"""
    bas = metin.find('{')
    son = metin.rfind('}')
    if bas < 0 or son < bas:
        raise ValueError('cevapta JSON yok')
    return json.loads(metin[bas:son + 1])


class LLMIstemcisi:

    def __init__(self, url='http://127.0.0.1:8080', model='yerel', zaman_asimi=5.0,
                 max_tokens=128, sistem_prompt=SISTEM_PROMPT, sema=KOMUT_SEMASI,
                 oturum=None):
        self.url = url.rstrip('/')
        self.model = model
        self.zaman_asimi = zaman_asimi
        self.max_tokens = max_tokens
        self.sistem_prompt = sistem_prompt
        self.sema = sema
        self.oturum = oturum or requests.Session()

    def istek_govdesi(self, metin):
        return {
            'model': self.model,
            'messages': [
                {'role': 'system', 'content': self.sistem_prompt},
                {'role': 'user', 'content': metin},
            ],
            'temperature': 0,
            'max_tokens': self.max_tokens,
            'cache_prompt': True,
            'response_format': {
                'type': 'json_schema',
                'json_schema': {'name': 'drone_komut', 'strict': True, 'schema': self.sema},
            },
            'chat_template_kwargs': {'enable_thinking': False},
        }

    def cevir(self, metin):
        """normalize metni komut adimlarina cevirir"""
        t0 = time.perf_counter()
        try:
            yanit = self.oturum.post(f'{self.url}/v1/chat/completions',
                                     json=self.istek_govdesi(metin), timeout=self.zaman_asimi)
            yanit.raise_for_status()
            ham = yanit.json()['choices'][0]['message'].get('content') or ''
        except (requests.RequestException, KeyError, IndexError, ValueError) as e:
            return LLMSonuc(sure_ms=(time.perf_counter() - t0) * 1000, hata=f'istek: {e}')
        sure = (time.perf_counter() - t0) * 1000
        try:
            adimlar = dogrula(_json_ayikla(ham))
        except (ValueError, SemaHatasi) as e:
            return LLMSonuc(ham=ham, sure_ms=sure, hata=f'gecersiz cevap: {e}')
        if tekrar_dongusu_mu(adimlar):
            return LLMSonuc(ham=ham, sure_ms=sure, hata='gecersiz cevap: tekrar dongusu')
        return LLMSonuc(adimlar=adimlar, ham=ham, sure_ms=sure)

    def saglikli(self):
        try:
            return self.oturum.get(f'{self.url}/health', timeout=2.0).status_code == 200
        except requests.RequestException:
            return False

    def isit(self):
        """acilista bir istek: model ve sistem prompt'u bellege/KV-cache'e alinir"""
        return self.cevir('kalk')
