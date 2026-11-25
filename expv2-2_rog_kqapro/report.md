# expv2-2: Reasoning on Graphs (RoG) vs. baseline, on KQA Pro

## Τι κάναμε

Υλοποιήσαμε τη μέθοδο **Reasoning on Graphs** (RoG, ICLR 2024, Luo et al.,
[arXiv:2310.01061](https://arxiv.org/abs/2310.01061),
[RManLuo/reasoning-on-graphs](https://github.com/RManLuo/reasoning-on-graphs))
**χωρίς το training κομμάτι** (το επίσημο repo χρησιμοποιεί fine-tuned LLM
ως "planner") — few-shot prompting με qwen3:14b αντί για trained planner.
Ίδιο setting με το [expv2-1 (ToG)](../expv2-1_tog_kqapro/report.md): ίδιο
`kb.json`, ίδιο δείγμα 30 ερωτήσεων (ίδιο seed στο ίδιο `val.json` →
ταυτόσημες ερωτήσεις), ίδιο μοντέλο, ίδιο EM/F1 scoring.

## Η μέθοδος (planning → retrieval → reasoning)

Σε αντίθεση με το ToG (επαναληπτική εξερεύνηση hop-by-hop με
prune/score/sufficiency-check loop), το RoG σχεδιάζει **ολόκληρο** το
μονοπάτι εκ των προτέρων σε **μία** κλήση, μετά ανακτά ντετερμινιστικά,
μετά απαντάει μία φορά — πολύ λιγότερες κλήσεις LLM ανά ερώτηση (2 vs
~5-7 στο ToG):

1. **Planning**: το LLM παράγει έως K υποψήφια "relation paths" (αλυσίδες
   1-2 ονομάτων σχέσεων, π.χ. `educated at -> located in the
   administrative territorial entity`) — στο επίσημο repo αυτό το κάνει
   ένα fine-tuned μοντέλο· εδώ το κάνουμε με few-shot prompting.
2. **Retrieval**: καθαρός ντετερμινιστικός **BFS** πάνω στο `kb.json`
   (αντιγραφή της δικής τους `bfs_with_rule`) — ξεκινώντας από το topic
   entity, ακολουθεί κυριολεκτικά τη σειρά σχέσεων κάθε plan, συλλέγει τα
   πραγματικά entity chains που ταιριάζουν. Καμία κλήση LLM εδώ.
3. **Reasoning**: το LLM απαντάει με βάση τα ανακτημένα μονοπάτια —
   ίδια λογική με το δικό τους "plug-and-play" mode (οποιοδήποτε LLM
   μπορεί να κάνει αυτό το βήμα, instruction text από το δικό τους
   `build_qa_input.py`'s `SAQ_RULE_INSTRUCTION`, προσαρμοσμένο στο δικό
   μας `ANSWER:` format για συγκρισιμότητα με το ToG).

## Εύρημα: το naive few-shot planning αποτυγχάνει χωρίς το σχήμα του γράφου

Δοκιμάσαμε πρώτα **naive** few-shot planning (μόνο γενικά παραδείγματα,
καμία πληροφορία για τις πραγματικές σχέσεις του γράφου μας) — το μοντέλο
μαντεύει σχέσεις άσχετες με το KB μας (π.χ. "Nintendo GameID" ως relation
name, ενώ είναι attribute key). Αποτέλεσμα: μόνο **2/30** ερωτήσεις
βρήκαν έστω ένα πραγματικό μονοπάτι στο γράφο — το naive RoG ουσιαστικά
**εκφυλίζεται σε baseline**.

Διορθώσαμε με **schema-aware** planning: δείχνουμε στο μοντέλο τις
πραγματικές σχέσεις που υπάρχουν στο topic entity (ίδια πληροφορία που
ήδη δείχνει το ToG prune step) και του ζητάμε το πρώτο hop να προέρχεται
υποχρεωτικά από εκεί. Grounded ερωτήσεις: **15/30** (με K=3 υποψήφια paths).

Στο πραγματικό RoG, αυτή τη γνώση σχήματος τη μαθαίνει ο planner μέσω
**training** (αποστάζει το σχήμα στα βάρη του μοντέλου). Χωρίς training,
πρέπει να του τη δώσουμε ρητά στο prompt — αυτό είναι το ακριβές σημείο
όπου η απουσία training κάνει πραγματική διαφορά.

**Αυξάνοντας K (πόσα υποψήφια paths ζητάμε ανά ερώτηση) από 3 σε 10**:
grounding 15/30 → **17/30**, EM σημαντικά καλύτερο. **Από 10 σε 20**:
grounding μένει **ίδιο** (17/30) και το EM/F1 του schema-aware variant
είναι **πανομοιότυπο** (0.500/0.513 overall, 0.538/0.554 subset και στα
δύο) — καθαρό **plateau**. Περισσότερα candidates βοήθησαν μέχρι ένα
σημείο (3→10), μετά σταμάτησαν να προσθέτουν τίποτα: το bottleneck δεν
είναι πια "πόσα paths προτείνει", είναι αλλού (πιθανόν ο δεύτερος κρίκος
του path, βλ. "Γνωστά όρια" παρακάτω). Το naive variant βελτιώθηκε λίγο
ακόμα στο K=20 (0.367→0.4 overall) **χωρίς** να αλλάξει το grounding rate
(4/30 και στα δύο K) — πιθανό θόρυβο/variance, όχι πραγματικό εύρημα.

## Αποτελέσματα (n=30, qwen3:14b, K=20)

| | EM | F1 |
|---|---|---|
| Baseline (qwen σκέτο) | 0.367 | 0.380 |
| RoG, naive few-shot | 0.400 | 0.420 |
| RoG, schema-aware few-shot | **0.500** | **0.513** |

Στο subset με linkable topic entity (n=26):

| | EM | F1 |
|---|---|---|
| Baseline (qwen σκέτο) | 0.423 | 0.438 |
| RoG, naive few-shot | 0.423 | 0.446 (ίδιο με baseline) |
| RoG, schema-aware few-shot | **0.538** | **0.554** |

**Σύγκριση με το ToG** (ίδιο ακριβώς δείγμα/μοντέλο, expv2-1): ToG EM=0.567
(0.615 στο subset) — ακόμα ελαφρώς καλύτερο από το RoG schema-aware, αλλά
η διαφορά μίκρυνε σημαντικά μετά την αύξηση του K, με πολύ λιγότερες
κλήσεις LLM ανά ερώτηση (2 vs ~5-7 στο ToG — iterative hop-by-hop
exploration έναντι ενός εφάπαξ plan).

## Ρητό παράδειγμα

**Ερώτηση**: *"How is John Bailey (the one whose CANTIC-ID is a11706788)
connected to Santa Clara University?"*
**Gold**: `educated at`
**Baseline**: "John Bailey is connected to Santa Clara University as a
professor in the Department of Electrical Engineering" — επινοημένο, λάθος.
**RoG (schema-aware)**: plan `educated at -> located in the administrative
territorial entity`, ανάκτηση βρήκε `John Bailey -- educated at -->
Santa Clara University` (ανάμεσα σε άλλα candidate μονοπάτια προς άλλα
πανεπιστήμια) → σωστή απάντηση: `educated at`.

Ενδιαφέρον: η **ίδια ακριβώς** ερώτηση διορθώθηκε και από το ToG στο
expv2-1 — καλό σημάδι συνέπειας ανάμεσα στις δύο μεθόδους.

## Γνωστά όρια

- Naive (χωρίς σχήμα) few-shot planning δεν δουλεύει στην πράξη — βλ. πάνω.
- Ακόμα και schema-aware, ο δεύτερος κρίκος ενός 2-hop path παραμένει
  "τυφλό μάντεμα" (δεν δείχνουμε σχέσεις 2ου hop) — πιθανός λόγος που το
  grounding rate (17/30, σταθερό σε K=10 ΚΑΙ K=20) είναι ακόμα πιο χαμηλό
  από το ToG's κάθε-hop grounding (26/30), και γιατί η αύξηση του K δεν
  βοηθάει άλλο πέρα από ένα σημείο.
- Ίδιο entity-linking/aggregation όριο με το ToG (βλ. expv2-1's report.md).
