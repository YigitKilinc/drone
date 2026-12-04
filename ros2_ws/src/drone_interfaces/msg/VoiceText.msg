# stt_node -> command_parser
string metin # stt ham çıktısı (normalizasyonu parser yapar)
string kaynak # mikrofon | dosya | telefon
string dosya # dosya modunda wav yolu (test eşleştirmesi için)
builtin_interfaces/Time t_konusma_bitti # t0: vad konuşma bitti (dosya modunda: dosya alındı)
builtin_interfaces/Time t_stt_bitti # t1: stt çıktı verdi
float32 konusma_s # konuşma parçasının uzunluğu
