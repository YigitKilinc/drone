"""gorev 4.6 ikinci tur: ilk modelin hata turlerine gore eklenen kaliplar"""

EK_SABLONLAR = {
    'alcal': [
        '{metre} metre daha in', '{metre} metre kadar in', '{metre} metre aşağı doğru in',
        'şimdi {metre} metre in', '{metre} metre in bakalım', 'bulunduğun yerden {metre} metre in',
        '{metre} metre aşağıya doğru alçal', 'olduğun yerden {metre} metre aşağı in',
    ],
    'yuksel': [
        '{metre} metre daha çık', '{metre} metre kadar çık', 'şimdi {metre} metre çık',
        'bulunduğun yerden {metre} metre yüksel', '{metre} metre yukarıya doğru çık',
    ],
    'irtifaya_cik': [
        '{irtifa} metreye kadar in', '{irtifa} metreye kadar çık', 'irtifayı {irtifa} metreye indir',
        '{irtifa} metre yüksekliğe in', 'yerden {irtifa} metreye çık', 'yerden {irtifa} metre yükseğe çık',
    ],
    'eve_don': [
        'eve uç', 'eve doğru git', 'evine git', 'eve geri git', 'hadi eve uç', 'eve doğru uç',
        'eve gidebilirsin', 'şimdi eve uç', 'üsse git', 'kalkış noktasına git',
    ],
    'git_koordinat': [
        'enlem {enlem} ve boylam {boylam}', 'konum enlem {enlem} boylam {boylam}',
        'hedef enlem {enlem} boylam {boylam}', '{enlem} enlemi {boylam} boylamı',
        'enlemi {enlem} boylamı {boylam} olan yere git', 'koordinatlar enlem {enlem} boylam {boylam}',
    ],
}

# sayi, yon ya da yer eksik -> bilinmiyor
EK_NEGATIFLER = [
    '30 m', 'yüz metre', 'yirmi metre hadi', 'tamam 100 metre', '70 metre lütfen', 'şimdi 40 metre',
    'iki yüz metre', '15 metre', 'otuz derece', 'kırk saniye', '5 metre bölü saniye',
    'doğuya uç', 'batıya uç hadi', 'kuzeye uç', 'sağa uç', 'ileri uç', 'geri uç', 'kuzeye doğru git',
    'güneye doğru uç', 'doğu tarafına git', 'batı yönüne uç', 'sola doğru uç',
    'en yakın yere uç', 'en yakın noktaya git', 'yakın bir yere git', 'en yakın yere götür',
    'en yakın binaya git', 'yakındaki bir yere uç', 'en yakın konuma git',
]
