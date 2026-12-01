# expv2-3: GNN-RAG (lean MVP) vs. ToG/RoG/baseline, στο KQA Pro

## Τι κάναμε

Υλοποιήσαμε μια **απλοποιημένη** εκδοχή του **GNN-RAG** (Mavromatis & Karypis,
ICLR/ACL Findings 2025, [arXiv:2405.20139](https://arxiv.org/abs/2405.20139),
[cmavro/GNN-RAG](https://github.com/cmavro/GNN-RAG)): μια **εκπαιδευμένη GNN**
σκοράρει candidate απαντήσεις πάνω σε ένα πυκνό retrieved subgraph, τα
μονοπάτια προς τα top candidates verbalize-άρονται, και ένα LLM (εδώ
qwen3:14b, plug-and-play — ίδιο μοτίβο με το δικό τους "χωρίς re-training"
mode) απαντάει τελικά. Ίδιο setting με
[expv2-1 (ToG)](../expv2-1_tog_kqapro/report.md) και
[expv2-2 (RoG)](../expv2-2_rog_kqapro/report.md): ίδιο `kb.json`, ίδιο
δείγμα 30 ερωτήσεων (seed=0 στο ίδιο `val.json`), ίδιο μοντέλο, ίδιο EM/F1.

**Γιατί εδώ ΔΕΝ μπορούσαμε να αποφύγουμε το training** (σε αντίθεση με το
ToG/RoG, όπου little-to-no training αντικαταστάθηκε με few-shot prompting):
η GNN δεν είναι LLM — είναι τυχαία αρχικοποιημένα βάρη χωρίς καμία
pretrained ικανότητα, άρα δεν υπάρχει "prompting" υποκατάστατο. Το μόνο
κομμάτι που παραμένει training-free είναι το **reasoning step** (το LLM
πάνω στα ανακτημένα μονοπάτια) — ακριβώς το ίδιο plug-and-play mode που
δείχνει κι ο ίδιος ο παρωχημένος κώδικας του paper.

## Mini job πριν το full training

Πριν δεσμευτούμε σε πλήρες training, τρέξαμε ένα μικρό mini-job (300 σειρές
data-prep + λίγα training steps σε GPU) για να εκτιμήσουμε τον χρόνο:

| Φάση | Μετρημένο (mini) | Scaled estimate (5000 ex × 5 epochs) |
|---|---|---|
| Data prep (CPU, BFS) | 4.1 ms/row | ~1.4 min |
| GPU training | 15.7 ms/step | ~6.5 min |
| **Σύνολο εκτίμηση** | | **~8 λεπτά** |

Σημείωση hardware: η πρώτη προσπάθεια εγκατάστασης PyTorch (`cu124` wheel)
απέτυχε στην RTX 5070 Ti — `CUDA error: no kernel image is available`,
επειδή το stable `cu124` build δεν έχει kernels για `sm_120` (Blackwell).
Λύση: `cu128` wheel (`torch==2.11.0+cu128`), confirmed με πραγματικό
matmul στο GPU.

## Αρχιτεκτονική (lean MVP, όχι literal ReaRev)

- **Retrieval**: BFS 2 hops από τα linked topic entities (ίδιος linker με
  ToG/RoG), πυκνό subgraph, cap 300 nodes — simplified stand-in για το
  PPR-based subgraph retrieval του πραγματικού GNN-RAG.
- **GNN**: 3-layer relational message passing (entity/relation embeddings
  dim 128, GRU update ανά layer, question encoding = mean-pooled word
  embeddings), σκοράρει κάθε node binary (είναι η gold απάντηση;). Simplified
  σε σχέση με το δικό τους ReaRev (dropped: multi-round question-aware
  re-attention, instruction decoding) — documented simplification, όχι
  literal reimplementation.
- **Training data**: παράγεται αυτόματα από `train.json` + `kb.json` (όχι
  χειροκίνητη annotation) — ίδια λογική με RoG/GNN-RAG: BFS από topic
  entity, label θετικό όποιο node ταιριάζει με το gold `answer` string.
  Μόνο ερωτήσεις με entity-valued answer είναι in-scope (ίδιος περιορισμός
  με ToG/RoG retrieval).

## Full training run

| | |
|---|---|
| Σαρωμένες γραμμές `train.json` | 94,376 (όλο το αρχείο) |
| Χρόνος σάρωσης | 396s (6.6 min), 4.2 ms/row |
| Usable examples | 24,584 (26% yield) |
| Train / dev split | 24,084 / 500 |
| Epochs | 3 (72,252 steps, batch=1) |
| Training time | 651s (**10.8 min**) — γρηγορότερο απ' το αρχικό mini-job estimate |
| Train loss | 0.026 → 0.014 |
| Dev loss | 0.0153 → 0.0143 (παρακολουθεί το train loss, καμία ένδειξη overfitting) |

## Bug που βρέθηκε (και διορθώθηκε) πριν το τελικό τρέξιμο

Στο πρώτο evaluation run, το flagship ερώτημα *"What is the connection
between Akshay Kumar to Amritsar?"* (gold: `place of birth`) **απέτυχε**
στο GNN-RAG, ενώ το ίδιο ερώτημα το είχαν διορθώσει και το ToG και το RoG
(βλ. τα δικά τους reports). Αιτία: ο κώδικας inference **απέκλειε τα seed
(topic) entities από τα candidates** — αλλά σε ερωτήσεις "connection
between A and B", το B linked-άρεται ΚΑΙ ως topic entity ΚΑΙ είναι η ίδια
η σωστή απάντηση. Το training ποτέ δεν απέκλειε seeds από τα θετικά labels
— άρα το inference ήταν ασυνεπές με το training. Διορθώθηκε (`gnnrag.py`):
(α) αφαιρέθηκε ο αποκλεισμός seeds από το ranking, (β) η αναζήτηση
μονοπατιού έγινε per-seed single-source BFS αντί για merged multi-source
BFS, ώστε να μπορεί να βρεθεί ακμή ΑΝΑΜΕΣΑ σε δύο seeds (μια merged BFS
σημαδεύει όλα τα seeds ως ήδη-επισκεμμένα end έτσι δεν ανακαλύπτει ποτέ
ακμή μεταξύ τους). Μετά τη διόρθωση, το ερώτημα Akshay Kumar/Amritsar
διορθώθηκε σωστά.

## Αποτελέσματα (n=30, qwen3:14b, ίδιο δείγμα με ToG/RoG)

| Μέθοδος | EM | F1 | Κλήσεις LLM/ερώτηση |
|---|---|---|---|
| Baseline (qwen σκέτο) | 0.367 | 0.380 | 1 |
| RoG, naive few-shot | 0.400 | 0.420 | 2 |
| **GNN-RAG (lean MVP)** | **0.400** | **0.430** | 1 (μόνο reasoning· retrieval+scoring χωρίς LLM) |
| RoG, schema-aware few-shot | 0.500 | 0.513 | 2 |
| ToG | 0.567 | 0.567 | ~5-7 |

**Grounding**: 26/30 ερωτήσεις βρήκαν topic entity και μη-κενό retrieved
subgraph (ίδιο rate με το ToG, αφού χρησιμοποιεί τον ίδιο linker) — αλλά το
GNN-RAG παραμένει στο επίπεδο του baseline/naive-RoG, **κάτω** από το
schema-aware RoG και το ToG.

## Γιατί το GNN-RAG δεν ξεπέρασε το RoG/ToG εδώ

Grounding υψηλό (26/30) αλλά accuracy χαμηλό σημαίνει: το μοντέλο βρίσκει
*κάποιο* μονοπάτι σχεδόν πάντα, αλλά συχνά **άσχετο ως προς τη σχέση** που
ζητάει η ερώτηση — ενδεικτικό παράδειγμα:

**Ερώτηση**: *"How is How I Met Your Mother related to Ernie Hudson?"*
**Gold**: `cast member`
**Topic entities linked**: how i met your mother, ernie hudson, ted (false
positive από τον linker — "ted" matched κάτι άσχετο, ίδιο γνωστό όριο με
ToG/RoG).
**GNN-RAG candidates**: `Hercules`, `P.S. I Love You`, `Craig Thomas` — όλα
θεματικά κοντά (ίδιο genre, ίδιο franchise, δημιουργός) αλλά ΚΑΝΕΝΑ δεν
είναι η σωστή σχέση, παρότι η πραγματική ακμή `How I Met Your Mother --
cast member --> Ernie Hudson` υπάρχει μέσα στο ίδιο retrieved subgraph.
**Απάντηση LLM**: "not related" — λάθος.

**Υπόθεση γιατί συμβαίνει αυτό**: το δικό μας lean GNN σκοράρει με βάση
mean-pooled question words χωρίς καμία ρητή αντιστοίχιση σχέσης-ονόματος —
μαθαίνει ένα γενικό "τοπολογική/θεματική εγγύτητα" σήμα, όχι relation-type
matching. Το RoG schema-aware αντίθετα δείχνει ρητά στο LLM τις πραγματικές
σχέσεις του topic entity (prompt-level περιορισμός), και το ToG κάνει
explicit LLM-driven pruning ανά hop — και τα δύο έχουν ρητό μηχανισμό να
προτιμήσουν τη "σωστή" σχέση, που το δικό μας distant-supervision σήμα
(μόνο "είναι αυτό το node η gold απάντηση;", καμία πληροφορία για ΠΟΙΑ
σχέση το συνδέει) δεν παρέχει. Αυτό είναι ακριβώς το είδος σήματος που το
πραγματικό ReaRev αντισταθμίζει με multi-round question-aware re-attention
πάνω στις σχέσεις — simplification που αποκόψαμε εδώ.

## Ρητό παράδειγμα επιτυχίας (μετά το bug fix)

**Ερώτηση**: *"What is the connection between Akshay Kumar to Amritsar?"*
**Gold**: `place of birth`
**GNN-RAG**: topic entities `Akshay Kumar`, `Amritsar` και οι δύο· μετά το
fix, το candidate ranking επέτρεψε να επιλεγεί το `Amritsar` (seed-entity)
ως top candidate, με μονοπάτι `Akshay Kumar -- place of birth --> Amritsar`
βρισκόμενο μέσω per-seed BFS από το `Akshay Kumar`. **Σωστή απάντηση.** Ίδιο
εύρημα με το ToG (expv2-1) και το RoG (expv2-2) στην ίδια ερώτηση — καλό
σημάδι συνέπειας ανάμεσα και στις τρεις μεθόδους.

## Γνωστά όρια

- **Ίδιος entity linker, ίδια γνωστά ψευδο-θετικά** με ToG/RoG (substring
  match σε ονόματα — π.χ. "ted" matched λάθος entity στο παράδειγμα πάνω).
- **Aggregation/counting ερωτήσεις** παραμένουν εκτός scope — το
  distant-supervision μας αγνοεί entities εκτός 2-hop BFS, ίδιο όριο με
  ToG/RoG's path-based evidence.
- **Lean MVP architecture** (hidden_dim=128, 3 layers, 3 epochs, καμία
  question-aware relation attention) — σκόπιμα απλοποιημένο για να μείνει
  ο χρόνος training σε ~10 λεπτά σε κοινό desktop GPU· το πραγματικό ReaRev
  (hidden_dim=50 αλλά πολλαπλά reasoning rounds + per-round attention) θα
  χρειαζόταν σημαντικά περισσότερη δουλειά για να αναπαραχθεί πιστά.
- **Top-K επιλογή candidates** γίνεται αμιγώς από το GNN score, χωρίς καμία
  LLM-level φιλτράρισμα σχέσης πριν το reasoning step (σε αντίθεση με RoG's
  σχήμα-aware planning ή ToG's hop-by-hop pruning) — πιθανή κύρια αιτία της
  χαμηλότερης ακρίβειας παρά το υψηλό grounding rate.
