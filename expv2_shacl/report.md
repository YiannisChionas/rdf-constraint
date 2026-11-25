# expv2_shacl: SHACL validation of the ToG/RoG retrieved subgraphs

## Σκοπός

Έλεγχος αν τα subgraphs που ανακτούν οι δικές μας pipelines (ToG's
`tog_triplets`, RoG's `aware_reasoning_paths`) είναι δομικά σωστά — όχι
έλεγχος του ίδιου του `kb.json` (415K ακμές, εκτός scope εδώ).

## Μέρος 1: βασικά δομικά shapes (`shapes/kqa_pro_shapes.ttl`)

- **Ακριβώς ένα `rdfs:label` ανά node** — ίδιος έλεγχος με το Hetionet PoC·
  ίδιο bug class θα έπιανε (π.χ. το ίδιο entity με διαφορετικό
  κεφαλαίο/πεζό σε δύο ερωτήσεις).
- **Καμία dangling αναφορά** (`sh:SPARQLTarget`): κάθε node που εμφανίζεται
  ως subject/object σε `kqa:` σχέση πρέπει να έχει δηλωμένο `rdf:type
  kqa:Entity`.

Επικυρώθηκαν με τεχνητά παραδείγματα πριν τρέξουν στα πραγματικά δεδομένα
(ένα καθαρό που περνάει, δύο σκόπιμα χαλασμένα που σωστά αποτυγχάνουν) —
ώστε το "0 violations" παρακάτω να είναι γνήσιο εύρημα, όχι vacuous pass.
Μεθοδολογία: ανά ερώτηση ξεχωριστά, ποτέ merged graph (μάθημα από το
exp1/shacl_poc).

| Run | Ερωτήσεις με μη-κενό subgraph | Violations | Warnings |
|---|---|---|---|
| ToG (expv2-1, `tog_triplets`) | 26/30 | 0 | 0 |
| RoG schema-aware (expv2-2, `aware_reasoning_paths`) | 17/30 | 0 | 0 |

Και τα δύο retrieval pipelines παράγουν δομικά καθαρά subgraphs — καμία
διπλή ετικέτα, καμία dangling αναφορά.

**Γιατί 0 violations δεν σημαίνει "το LLM δεν χαλλουσινάρει"**: το LLM
προτείνει μόνο strings (ονόματα σχέσεων)· ο δικός μας ντετερμινιστικός
κώδικας (BFS retrieval) τα επαληθεύει κόντρα στο πραγματικό `kb.json` και
πετάει σιωπηλά ό,τι δεν ταιριάζει — ό,τι καταλήγει στο retrieved subgraph
είναι πάντα κυριολεκτικό αντίγραφο πραγματικής ακμής. Η αναξιοπιστία του
μοντέλου φαίνεται ως κενή ανάκτηση (λίγα grounded paths), όχι ως δομικά
σκουπίδια — ίδιο αρχιτεκτονικό μοτίβο με το "JSON-schema + deterministic
rendering" σε όλο το project.

## Μέρος 2: data-driven domain/range induction (`profile_schema.py`)

Το KQA Pro δεν έχει δηλωμένο fixed metagraph σαν το Hetionet. Αντί να
επινοήσουμε domain/range ανά relation, το **επάγουμε εμπειρικά**: για κάθε
relation που όντως εμφανίζεται στα runs μας, σαρώνουμε όλο το `kb.json`
(~17K entities) και κρατάμε τα 5 συχνότερα `instanceOf` concepts στη θέση
subject/object ως induced domain/range (`sh:targetSubjectsOf` + `sh:or`
πάνω σε `sh:class`).

**Αποτέλεσμα όταν το τρέξαμε πάνω στα ίδια retrieved subgraphs**: 222
violations (ToG), 91 (RoG) — πολύ περισσότερα απ' το Μέρος 1.

**Έλεγχος αν είναι γνήσια λάθη**: δειγματοληπτικός έλεγχος έδειξε ότι είναι
**false positives**, όχι bugs:
- `selenium` (instanceOf: *chemical element*) flagged στο `named after`
  επειδή το top-5 range (τόποι) δεν περιλαμβάνει "chemical element" — αλλά
  "selenium named after Selene" είναι σωστό γεγονός, απλά σπάνιο usage.
- `winnie the pooh` (instanceOf: *animated feature film*) flagged στο
  `genre` επειδή το top-5 domain έχει `film` αλλά όχι ειδικά `animated
  feature film`.

**Προσπάθεια διόρθωσης**: γράψαμε `concepts.py` (ancestor closure πάνω στη
ταξινομία concepts — αν `animated feature film` → instanceOf → `film`,
μετράμε/ελέγχουμε και τα δύο, όχι μόνο το άμεσο). Σωστά υλοποιημένο, **0
πρακτική βελτίωση** (222 violations πριν, 222 μετά — ακριβώς ίδιο νούμερο).
Αιτία: **429/794 (54%) των concepts του KQA Pro έχουν εντελώς κενό
`instanceOf`** — π.χ. το `animated feature film` δεν έχει δηλωμένο γονέα
καθόλου μέσα στο `kb.json`. Η ταξινομία είναι σε μεγάλο βαθμό επίπεδη/
αποσυνδεδεμένη· το ancestor closure δεν έχει τίποτα να σκαρφαλώσει.

**Συμπέρασμα**: η top-5 εμπειρική induction (με ή χωρίς ancestor closure)
παράγει πολλά false positives για relations με νόμιμη, ευρεία ποικιλία
χρήσης (π.χ. "named after" ισχύει εξίσου για τόπους, χημικά στοιχεία,
ανθρώπους) — είναι πιο χρήσιμη ως "πόσο τυπική είναι αυτή η χρήση" παρά ως
σκληρός ανιχνευτής σφαλμάτων, λόγω της σπάνια-συνδεδεμένης ταξινομίας του
ίδιου του dataset. Καταγράφεται ως γνωστό όριο, όχι διορθώνεται άλλο προς
το παρόν (θα χρειαζόταν πολύ μεγαλύτερο top-N ή εντελώς διαφορετική
μέθοδο, π.χ. ML-based schema induction, εκτός scope εδώ).
