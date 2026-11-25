# expv2-2: RoG (naive vs. schema-aware few-shot) vs. baseline, on KQA Pro

- Model: qwen3:14b
- Sample size: 30 (same seed/file as expv2-1_tog_kqapro -> identical questions)
- Questions with no linkable topic entity: 4/30

## Overall (all questions)

| | EM | F1 |
|---|---|---|
| Baseline (qwen alone) | 0.367 | 0.38 |
| RoG, naive few-shot (no schema shown) | 0.367 | 0.387 |
| RoG, schema-aware few-shot | 0.433 | 0.472 |

## Subset with a linkable topic entity (n=26)

| | EM | F1 |
|---|---|---|
| Baseline (qwen alone) | 0.423 | 0.438 |
| RoG, naive few-shot | 0.385 | 0.408 |
| RoG, schema-aware few-shot | 0.462 | 0.506 |

- Questions where naive planning retrieved >=1 real graph path: 2/30
- Questions where schema-aware planning retrieved >=1 real graph path: 15/30

## Per-question detail

- Q: Which person who did not die in 30 BC is identified by ISNI 0000 0000 3228 1047?
  gold='Jon Anderson' | baseline='Napoleon Bonaparte' (EM=False) | naive='Marcus Junius Brutus' (EM=False, n_paths=0) | aware='Marcus Junius Brutus' (EM=False, n_paths=0)
- Q: How many US cities have the demonym Angeleno or have a founding year besides 1830?
  gold='478' | baseline='1' (EM=False) | naive='1' (EM=False, n_paths=0) | aware='1' (EM=False, n_paths=1)
- Q: Is the Twitter username of a person, who is the presenter of  American Idol (the one that received 59th Primetime Emmy Awards), DwayneWade (the subscription number of this statement is 17045544) ?
  gold='no' | baseline='No' (EM=True) | naive='no' (EM=True, n_paths=0) | aware='no' (EM=True, n_paths=0)
- Q: What number of unitary states have an inflation rate higher than the 6800 percentage?
  gold='1' | baseline='0' (EM=False) | naive='0' (EM=False, n_paths=0) | aware='0' (EM=False, n_paths=0)
- Q: Was Bolt (the one whose Nintendo GameID is RLUR4Q) not published in Europe in 2019 ?
  gold='yes' | baseline='No' (EM=False) | naive='yes' (EM=True, n_paths=0) | aware='yes' (EM=True, n_paths=0)
- Q: how many philosophy belong to either the work field of Arthur Schopenhauer or that is a part of ethics
  gold='2' | baseline='2' (EM=True) | naive='0' (EM=False, n_paths=0) | aware='0' (EM=False, n_paths=0)
- Q: What is the one with the larger duration, In the Name of the King or The Phantom (which was produced by Paramount Pictures)
  gold='In the Name of the King' | baseline='In the Name of the King' (EM=True) | naive='In the Name of the King' (EM=True, n_paths=0) | aware='In the Name of the King' (EM=True, n_paths=12)
- Q: For the animated-feature film that has Chris Evans (the one that was born in Boston) as a voice actor (the character role of this statement is Casey Jones), where is it published on its 2008-02-08 publication date?
  gold='Japan' | baseline='Walt Disney Studios Home Entertainment' (EM=False) | naive='Walt Disney Studios Motion Pictures' (EM=False, n_paths=0) | aware='United States of America' (EM=False, n_paths=3)
- Q: Which has less cost, Seven Psychopaths or Home Alone starring Hope Davis?
  gold='Seven Psychopaths' | baseline='Home Alone starring Hope Davis' (EM=False) | naive='Home Alone starring Hope Davis' (EM=False, n_paths=0) | aware='Home Alone starring Hope Davis' (EM=False, n_paths=0)
- Q: How many names given to females match the name given to Helen Hunt or the name given to Boston-born William Morris ?
  gold='2' | baseline='1' (EM=False) | naive='2' (EM=True, n_paths=0) | aware='2' (EM=True, n_paths=13)
- Q: What national association football team is located in Belgium?
  gold='Belgium national football team' | baseline='Belgium national football team' (EM=True) | naive='Belgium national football team' (EM=True, n_paths=0) | aware='Belgium national football team' (EM=True, n_paths=20)
- Q: Was the association football club with the website of http://www.uniaodeleiria.pt/ founded after 1694?
  gold='yes' | baseline='yes' (EM=True) | naive='yes' (EM=True, n_paths=0) | aware='yes' (EM=True, n_paths=0)
- Q: How many rivers are not 59.6 km long?
  gold='8' | baseline='0' (EM=False) | naive='0' (EM=False, n_paths=0) | aware='0' (EM=False, n_paths=0)
- Q: What was the work that Laurence Mark was nominated for the Academy Award for Best Picture about?
  gold='69th Academy Awards' | baseline='The work was "The Last Emperor"' (EM=False) | naive='Fanny and Alexander' (EM=False, n_paths=5) | aware='American Indian Wars' (EM=False, n_paths=8)
- Q: Regarding Chester—which is the HQ site of Philadelphia Union—what's the language pertaining to its http://www.chestercity.com website?
  gold='English' | baseline='English' (EM=True) | naive='English' (EM=True, n_paths=0) | aware='English' (EM=True, n_paths=4)
- Q: Since when has Harare been the twinned administrative body of Munich (the one whose ISNI is 0000 0001 2189 3141)?
  gold='1996-01-01' | baseline='1991' (EM=False) | naive='1994' (EM=False, n_paths=0) | aware='1992' (EM=False, n_paths=20)
- Q: Which has lower elevation above sea level, Zürich or Luxembourg whose population is 75399?
  gold='Luxembourg' | baseline='Luxembourg' (EM=True) | naive='Luxembourg' (EM=True, n_paths=0) | aware='Luxembourg' (EM=True, n_paths=0)
- Q: Does El Paso County (whose FIPS 6-4 for US counties is 08041) or Nye County have the larger area?
  gold='Nye County' | baseline='El Paso County' (EM=False) | naive='El Paso County' (EM=False, n_paths=0) | aware='El Paso County' (EM=False, n_paths=20)
- Q: Who has more children, Jon Favreau, who began his career in 1992, or Warren G. Harding, who died after a myocardial infarction?
  gold='Jon Favreau' | baseline='Jon Favreau' (EM=True) | naive='Jon Favreau' (EM=True, n_paths=0) | aware='Jon Favreau' (EM=True, n_paths=0)
- Q: Does Yiddish or Dutch (whose GOST 7.75–97 code is нид 495) have more speakers?
  gold='Dutch' | baseline='Yiddish' (EM=False) | naive='Yiddish' (EM=False, n_paths=0) | aware='Yiddish' (EM=False, n_paths=0)
- Q: How many crimes are in country of France or have Iconclass notation 44G544?
  gold='2' | baseline='Not applicable' (EM=False) | naive='0' (EM=False, n_paths=0) | aware='0' (EM=False, n_paths=5)
- Q: Is the Munzinger IBA of the person that lives in the Cork the same as 00000018201?
  gold='no' | baseline='No' (EM=True) | naive='yes' (EM=False, n_paths=0) | aware='no' (EM=True, n_paths=0)
- Q: How is John Bailey (the one whose CANTIC-ID is a11706788) connected to Santa Clara University?
  gold='educated at' | baseline='John Bailey is connected to Santa Clara University as a professor in the Department of Electrical Engineering' (EM=False) | naive='John Bailey is a professor at Santa Clara University' (EM=False, n_paths=0) | aware='educated at' (EM=True, n_paths=5)
- Q: Who is taller, Stevie Nicks or Tim Robbins?
  gold='Tim Robbins' | baseline='Tim Robbins' (EM=True) | naive='Tim Robbins' (EM=True, n_paths=0) | aware='Tim Robbins' (EM=True, n_paths=0)
- Q: Was the person with ISNI 0000 0001 1953 270X born after 1942?
  gold='yes' | baseline='No' (EM=False) | naive='Yes' (EM=True, n_paths=0) | aware='Yes' (EM=True, n_paths=0)
- Q: How is How I Met Your Mother related to Ernie Hudson?
  gold='cast member' | baseline='Ernie Hudson guest-starred in an episode of How I Met Your Mother' (EM=False) | naive='Ernie Hudson did not appear in How I Met Your Mother' (EM=False, n_paths=0) | aware='Not related' (EM=False, n_paths=20)
- Q: How many non-metro district comprise an enclave within Woking (the one whose OS grid reference is TQ0040358550) or consist of an area of less than 690,000 hectares ?
  gold='2' | baseline='0' (EM=False) | naive='0' (EM=False, n_paths=0) | aware='0' (EM=False, n_paths=3)
- Q: What is the determination method of 79, the ranking of the national association football team that has member Ben Sahar?
  gold='FIFA World Rankings' | baseline='79' (EM=False) | naive='79' (EM=False, n_paths=20) | aware='79' (EM=False, n_paths=20)
- Q: What is the connection between Akshay Kumar to Amritsar?
  gold='place of birth' | baseline='Akshay Kumar is not directly connected to Amritsar in a notable way' (EM=False) | naive='Akshay Kumar is connected to Amritsar as he was born there' (EM=False, n_paths=0) | aware='place of birth and residence' (EM=False, n_paths=3)
- Q: Is The Adventures of Pluto Nash or The Rose the longer work?
  gold='The Rose' | baseline='The Rose' (EM=True) | naive='The Adventures of Pluto Nash' (EM=False, n_paths=0) | aware='The Adventures of Pluto Nash' (EM=False, n_paths=0)