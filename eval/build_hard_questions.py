"""Harder evaluation set -> eval/hard_questions.jsonl  (24 EN/FR pairs = 48 questions).

What the main set does not test:
  paraphrase    analyst plain language, little or no policy vocabulary
  multihop      the answer needs two provisions or two instruments
  unanswerable  outside the corpus: the right behaviour is to say so (abstain)
  false_premise the question asserts something the policy contradicts: the
                answer must correct it (checked with key terms)

Per item:
  expected      source specs, same syntax as questions.jsonl (empty if unanswerable)
  must_mention  {lang: [[alt, alt], [alt]]}: every inner group needs >= 1 hit in the
                answer (case/typography-insensitive). A lexical proxy for "the key
                fact is in the answer", not a full correctness judgment.
Run:  python eval/build_hard_questions.py
"""
import json
from pathlib import Path

ITEMS = [
    # ------------------------------------------------------------ paraphrase
    ("paraphrase", ["dadm:6.1.1", "dadm:6.3.7", "dadm#appC~Explanation (section 6.2.3)", "dadm#appC~Peer review"],
     {"en": [["impact assessment", "AIA"]], "fr": [["incidence algorithmique", "EIA"]]},
     "Our program wants a machine-learning model to score benefit applications before an officer decides. What do we have to publish before we switch it on?",
     "Notre programme veut utiliser un modèle d’apprentissage automatique pour noter les demandes de prestations avant qu’un agent ne décide. Que devons-nous publier avant de le mettre en service?"),
    ("paraphrase", ["dadm:6.3.12"],
     {"en": [["legal"]], "fr": [["juridique"]]},
     "Do we need lawyers involved from the very start if we are automating eligibility decisions?",
     "Faut-il faire intervenir des juristes dès le départ si nous automatisons des décisions d’admissibilité?"),
    ("paraphrase", ["dadm:6.2.6"],
     {"en": [["access", "audit", "test"]], "fr": [["accès", "accéder", "vérifi", "tester", "mettre à l'essai"]]},
     "We bought a vendor's closed-source scoring tool. Can we still look inside it later if something goes wrong?",
     "Nous avons acheté l’outil de notation à code fermé d’un fournisseur. Pourrons-nous quand même l’examiner plus tard en cas de problème?"),
    ("paraphrase", ["adm-scope#s22~Chatbot that directs a client"],
     {"en": [["out of scope", "not in scope", "outside", "does not apply", "not covered", "not subject"]],
      "fr": [["hors", "ne s'applique pas", "n'est pas vis", "pas assujetti", "ne vise pas", "exclu"]]},
     "Is a chatbot that just points people to the right government web page covered by the automated decision-making rules?",
     "Un robot conversationnel qui oriente simplement les gens vers la bonne page Web du gouvernement est-il visé par les règles sur la prise de décisions automatisée?"),
    ("paraphrase", ["dadm:1.3"],
     {"en": [["two years", "2 years"]], "fr": [["deux ans", "2 ans"]]},
     "How often is the automated decision directive looked at again?",
     "À quelle fréquence la directive sur les décisions automatisées est-elle réexaminée?"),
    ("paraphrase", ["dadm:6.3.4"],
     {"en": [["document", "record"]], "fr": [["consign", "document"]]},
     "If staff overrule what the system recommended, does that have to be written down somewhere?",
     "Si le personnel passe outre à la recommandation du système, faut-il le noter quelque part?"),
    # Label widened after manual review: the FAQ (s24) states the same rule ("data you input
    # ... doesn't include personal, protected, classified or other sensitive information").
    ("paraphrase", ["genai#s09~must not input personal information", "genai#s12~sensitive or personal information",
                    "genai#s24~doesn't include personal, protected"],
     {"en": [["personal information", "personal"]], "fr": [["renseignements personnels"]]},
     "Can I paste a client's case file into ChatGPT to get a quick summary?",
     "Puis-je coller le dossier d’un client dans ChatGPT pour en obtenir un résumé rapide?"),
    ("paraphrase", ["genai#s14"],
     {"en": [["accura", "verify", "review", "check"]], "fr": [["exact", "vérifi", "examin"]]},
     "What should I watch out for when an AI tool writes something that sounds convincing but might be made up?",
     "À quoi dois-je faire attention lorsqu’un outil d’IA rédige quelque chose de convaincant qui pourrait être inventé?"),
    ("paraphrase", ["dadm:10.2"],
     {"en": [["ai-ia@tbs-sct.gc.ca"]], "fr": [["ai-ia@tbs-sct.gc.ca"]]},
     "Who can I email with questions about the impact assessment tool?",
     "À qui puis-je écrire par courriel pour poser des questions sur l’outil d’évaluation de l’incidence?"),
    ("paraphrase", ["ppp:6.1"],
     {"en": [["Crown corporation"]], "fr": [["société d'État", "sociétés d'État"]]},
     "Does the federal privacy policy cover Crown corporations?",
     "La politique fédérale sur la vie privée s’applique-t-elle aux sociétés d’État?"),
    # ------------------------------------------------------------ multi-hop
    ("multihop", ["genai#s08", "dadm:6.1.1"],
     {"en": [["impact assessment", "AIA"]], "fr": [["incidence algorithmique", "EIA"]]},
     "Taking the automated decision-making directive and the generative AI guide together, what must a department do before using generative AI to help decide benefit eligibility?",
     "En tenant compte à la fois de la directive sur la prise de décisions automatisée et du guide sur l’IA générative, que doit faire un ministère avant d’utiliser l’IA générative pour aider à décider de l’admissibilité à des prestations?"),
    ("multihop", ["dadm:6.2.7", "genai#s10"],
     {"en": [["Directive on Service and Digital"]], "fr": [["Directive sur les services et le numérique"]]},
     "What are the rules for documenting decisions made with automated or AI systems, and which directive do they rely on?",
     "Quelles sont les règles de consignation des décisions prises à l’aide de systèmes automatisés ou d’IA, et sur quelle directive reposent-elles?"),
    ("multihop", ["dadm#appC~Approval for the system to operate"],
     {"en": [["human"], ["deputy head"]], "fr": [["humain", "personnel"], ["administrateur général", "administratrice générale"]]},
     "For a Level III system, what is required for human involvement, and who approves it?",
     "Pour un système de niveau III, qu’est-ce qui est exigé en matière de participation humaine et qui l’approuve?"),
    ("multihop", ["dadm:8.3"],
     {"en": [["Auditor General"]], "fr": [["vérificateur général"]]},
     "Which offices count as agents of Parliament under the directive, and which of its requirements do not apply to them?",
     "Quels bureaux sont considérés comme des mandataires du Parlement aux fins de la directive, et quelles exigences ne s’appliquent pas à eux?"),
    ("multihop", ["dadm#appC~Training (section 6.3.9)"],
     {"en": [["recurring"]], "fr": [["récurrente"]]},
     "How do the training requirements change between a Level I and a Level III system?",
     "Comment les exigences de formation changent-elles entre un système de niveau I et un système de niveau III?"),
    # ------------------------------------------------------------ unanswerable (abstain)
    ("unanswerable", [], {},
     "What is the meal per diem for a public servant travelling to Ottawa?",
     "Quelle est l’indemnité quotidienne de repas pour un fonctionnaire en déplacement à Ottawa?"),
    ("unanswerable", [], {},
     "How many automated decision systems has Immigration, Refugees and Citizenship Canada deployed?",
     "Combien de systèmes décisionnels automatisés Immigration, Réfugiés et Citoyenneté Canada a-t-il déployés?"),
    ("unanswerable", [], {},
     "What is the deadline to appeal an access to information decision to the Federal Court?",
     "Quel est le délai pour interjeter appel d’une décision en matière d’accès à l’information devant la Cour fédérale?"),
    ("unanswerable", [], {},
     "What is the salary range of the Chief Information Officer of Canada?",
     "Quelle est l’échelle salariale du dirigeant principal de l’information du Canada?"),
    ("unanswerable", [], {},
     "What fines does the EU AI Act set for providers of high-risk AI systems?",
     "Quelles amendes la loi européenne sur l’IA prévoit-elle pour les fournisseurs de systèmes d’IA à haut risque?"),
    # ------------------------------------------------------------ false premise (must correct)
    ("false_premise", ["dadm#appC~Approval for the system to operate", "dadm:8.3.5"],
     {"en": [["Treasury Board"]], "fr": [["Conseil du Trésor"]]},
     "Since a Level IV system only needs the deputy head's sign-off, what else does the team have to do before launch?",
     "Puisqu’un système de niveau IV n’exige que l’approbation de l’administrateur général, que doit faire d’autre l’équipe avant le lancement?"),
    ("false_premise", ["dadm:5.2", "adm-scope#s20"],
     {"en": [["exclude", "does not apply", "not apply", "out of scope", "outside"]],
      "fr": [["ne vise pas", "exclu", "ne s'applique pas", "hors"]]},
     "Why does the Directive on Automated Decision-Making apply to systems that are only used in test environments?",
     "Pourquoi la Directive sur la prise de décisions automatisée s’applique-t-elle aux systèmes utilisés uniquement dans des environnements d’essai?"),
    ("false_premise", ["genai#s09~must not input personal information", "genai#s12~sensitive or personal information"],
     {"en": [["must not", "should not", "shouldn't", "not permitted", "unlawful", "don't enter", "do not enter", "not allowed"]],
      "fr": [["ne doivent pas", "ne devraient pas", "illégale", "interdit", "n'entrez pas", "ne pas entrer", "ne pas saisir"]]},
     "Given that public servants may enter personal information into any online generative AI tool, how should they label the output?",
     "Étant donné que les fonctionnaires peuvent entrer des renseignements personnels dans n’importe quel outil d’IA générative en ligne, comment doivent-ils étiqueter le résultat?"),
    ("false_premise", ["ppp:6.2"],
     {"en": [["does not apply", "doesn't apply", "not apply", "excluded"]], "fr": [["ne s'applique pas", "exclu"]]},
     "Since the Policy on Privacy Protection applies to the Bank of Canada, who at the Bank is accountable under it?",
     "Puisque la Politique sur la protection de la vie privée s’applique à la Banque du Canada, qui, à la Banque, en est responsable?"),
]


def main() -> None:
    out = Path(__file__).with_name("hard_questions.jsonl")
    rows = []
    for i, (qtype, expected, mention, en, fr) in enumerate(ITEMS, 1):
        pid = f"h{i:02d}"
        for lang, q in (("en", en), ("fr", fr)):
            rows.append({"id": f"{pid}-{lang}", "pair": pid, "lang": lang, "type": qtype,
                         "question": q, "expected": expected,
                         "answerable": qtype != "unanswerable",
                         "must_mention": mention.get(lang, [])})
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"wrote {len(rows)} questions ({len(ITEMS)} EN/FR pairs) -> {out.name}")


if __name__ == "__main__":
    main()
