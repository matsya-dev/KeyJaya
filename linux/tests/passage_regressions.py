"""Expected editor text for the reported Roman and Legacy passage regressions."""
ROMAN = [
    ("‘krsna’ and gopis’ — The Kauravas; maya Hiranyakasipu prasadam Srimad-Bhagavatam.",
     "‘kṛṣṇa’ and gopīs’ — The Kauravas; māyā Hiraṇyakaśipu prasādam Śrīmad-Bhāgavatam."),
    ("Santanu Sambara Rahu Radha-Krsna Gaura-Nitai Radha-Madhava Navadvipa-Dhama PhD.",
     "Śantanu Śambara Rāhu Rādhā-Kṛṣṇa Gaura-Nitāi Rādhā-Mādhava Navadvīpa-Dhāma PhD."),
    ("José vis-à-vis déjà vu; Yādavas Vṛṣṇis. raja",
     "José vis-à-vis déjà vu; Yādavas Vṛṣṇis. rāja"),
    ("aham iha evam gata-vyathāḥ mukta-kilbiṣaḥ guru-krsna-",
     "aham iha evam gata-vyathāḥ mukta-kilbiṣaḥ guru-kṛṣṇa-"),
    ("'vrndavana'-name\t।  ॥\t ", "'vṛndāvana'-name\t।  ॥\t "),
    ("Gita Radhe das Vasistha gurukula", "Gītā Rādhe dās Vasiṣṭha gurukula"),
]
LEGACY = ("puruña kñatriya Kurukñetra mukhottçaù", "puruṣa kṣatriya Kurukṣetra mukhottśaḥ")
SCAGOUDY = [
    (ROMAN[0][0], "‘kåñëa’ and gopés’ — The Kauravas; mäyä Hiraëyakaçipu prasädam Çrémad-Bhägavatam."),
    (ROMAN[1][0], "Çantanu Çambara Rähu Rädhä-Kåñëa Gaura-Nitäi Rädhä-Mädhava Navadvépa-Dhäma PhD."),
    ("Yädavas Våñëis. raja", "Yädavas Våñëis. räja"),
    ("aham iha evam gata-vyathäù mukta-kilbiñaù guru-krsna-",
     "aham iha evam gata-vyathäù mukta-kilbiñaù guru-kåñëa-"),
    (ROMAN[4][0], "'våndävana'-name\t।  ॥\t "),
    (ROMAN[5][0], "Gétä Rädhe däs Vasiñöha gurukula"),
    ("puruña kñatriya Kurukñetra mukhottçaù K", "puruña kñatriya Kurukñetra mukhottçaù Kåñëa"),
]
