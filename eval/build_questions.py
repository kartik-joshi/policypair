"""Source of truth for the evaluation set -> eval/questions.jsonl.

Each item is a matched EN/FR pair asking the same thing. `expected` lists
language-independent source specs; a retrieved chunk matches if ANY spec does:

  "doc:6.3.1"          clause match (hierarchical: 6.3 ~ 6.3.1 ~ 6.3.1.2)
  "doc#appC"           chunk sits under heading anchor appC
  "doc#appC~needle"    ... and the ENGLISH text of the pair contains `needle`

Run:  python eval/build_questions.py
"""
import json
from pathlib import Path

PAIRS = [
    # ---------------------------------------------------------------- DADM
    ("factoid", ["dadm:1.1"],
     "When did the Directive on Automated Decision-Making take effect, and when was compliance required?",
     "Quand la Directive sur la prise de décisions automatisée est-elle entrée en vigueur et à quelle date la conformité était-elle exigée?"),
    ("factoid", ["dadm:1.2.1"],
     "By what date must automated decision systems developed before June 24, 2025 comply with the new or updated requirements?",
     "À quelle date les systèmes décisionnels automatisés élaborés avant le 24 juin 2025 doivent-ils se conformer aux exigences nouvelles ou mises à jour?"),
    ("procedural", ["dadm:6.1.1"],
     "What has to be done with the algorithmic impact assessment before an automated decision system goes into production?",
     "Que faut-il faire de l’évaluation de l’incidence algorithmique avant la mise en production d’un système décisionnel automatisé?"),
    ("procedural", ["dadm:6.2.1", "dadm:6.2.2", "dadm#appC~Notice (sections 6.2.1"],
     "What notice must be given to clients when a decision will be made or assisted by an automated decision system?",
     "Quel avis faut-il donner aux clients lorsqu’une décision sera prise ou appuyée par un système décisionnel automatisé?"),
    ("procedural", ["dadm:6.2.6"],
     "If a department uses a proprietary licence for an automated decision system, what rights must it keep?",
     "Si un ministère utilise une licence exclusive pour un système décisionnel automatisé, quels droits doit-il conserver?"),
    ("procedural", ["dadm:6.3.1"],
     "What must be tested before an automated decision system is put into production?",
     "Que faut-il mettre à l’essai avant qu’un système décisionnel automatisé soit mis en production?"),
    ("factoid", ["dadm:6.3.3"],
     "Which laws must the testing and monitoring of automated decision systems be consistent with when assessing human rights?",
     "Avec quelles lois la mise à l’essai et la surveillance des systèmes décisionnels automatisés doivent-elles être conformes lorsqu’elles évaluent les droits de la personne?"),
    ("procedural", ["dadm:6.3.12"],
     "When should a department consult its legal services on an automation project?",
     "À quel moment un ministère doit-il consulter ses services juridiques au sujet d’un projet d’automatisation?"),
    ("factoid", ["dadm#appC~Approval for the system to operate", "dadm:8.3.5"],
     "Who must approve a Level IV automated decision system before it can operate?",
     "Qui doit approuver un système décisionnel automatisé de niveau IV avant qu’il puisse être utilisé?"),
    ("comparative", ["dadm#appC~Peer review (section 6.3.7)", "dadm:6.3.7"],
     "How do the peer review requirements differ between impact Level II and Level IV systems?",
     "En quoi les exigences d’examen par les pairs diffèrent-elles entre les systèmes de niveau d’incidence II et de niveau IV?"),
    ("factoid", ["dadm#appC~Ensuring human involvement", "dadm:6.3.13"],
     "At impact Level III, can an automated decision system make the final decision without a human?",
     "Au niveau d’incidence III, un système décisionnel automatisé peut-il prendre la décision finale sans intervention humaine?"),
    ("procedural", ["dadm:6.4.1"],
     "What must clients be told about challenging a decision made with an automated decision system?",
     "Que faut-il dire aux clients sur la contestation d’une décision prise à l’aide d’un système décisionnel automatisé?"),
    ("procedural", ["dadm:6.5.1", "dadm:6.5.2"],
     "What information about an automated decision system must be published on the Open Government Portal?",
     "Quels renseignements sur un système décisionnel automatisé doivent être publiés sur le Portail du gouvernement ouvert?"),
    ("factoid", ["dadm:8.3.4", "dadm:8.3"],
     "Are agents of Parliament required to publish their algorithmic impact assessments on the Open Government Portal?",
     "Les agents du Parlement sont-ils tenus de publier leurs évaluations de l’incidence algorithmique sur le Portail du gouvernement ouvert?"),
    ("definition", ["dadm#appA~automated decision system: Any technology"],
     "How does the directive define an automated decision system?",
     "Comment la directive définit-elle un système décisionnel automatisé?"),
    # ---------------------------------------------------------------- Scope guide
    ("factoid", ["adm-scope#s05"],
     "What are the five key elements that must all be met for a system to fall within the scope of the Directive on Automated Decision-Making?",
     "Quels sont les cinq éléments clés qui doivent tous être réunis pour qu’un système soit visé par la Directive sur la prise de décisions automatisée?"),
    ("factoid", ["adm-scope#s07"],
     "Is the Canada Revenue Agency subject to the Directive on Automated Decision-Making?",
     "L’Agence du revenu du Canada est-elle assujettie à la Directive sur la prise de décisions automatisée?"),
    ("procedural", ["adm-scope#s09", "adm-scope#s08~significantly modified"],
     "What kinds of modifications to an existing system would require it to comply with the directive?",
     "Quels types de modifications apportées à un système existant l’obligeraient à se conformer à la directive?"),
    ("scenario", ["adm-scope#s17~Not replacing or assisting judgment", "adm-scope#s22~legislatively defined rules"],
     "Is a system that limits program eligibility to people aged 18 or over, as the regulation clearly requires, in scope of the directive?",
     "Un système qui limite l’admissibilité à un programme aux personnes de 18 ans ou plus, comme l’exige clairement le règlement, est-il visé par la directive?"),
    ("scenario", ["adm-scope#s19", "dadm#appA~production: An automated decision system is in production"],
     "Is a pilot or beta test whose outputs affect real clients considered to be in production?",
     "Un projet pilote ou un essai bêta dont les résultats touchent de vrais clients est-il considéré comme étant en production?"),
    ("comparative", ["psd:6.3", "adm-scope#s24"],
     "Do the Policy on Service and Digital and the Directive on Automated Decision-Making apply to national security systems?",
     "La Politique sur les services et le numérique et la Directive sur la prise de décisions automatisée s’appliquent-elles aux systèmes de sécurité nationale?"),
    # ---------------------------------------------------------------- Generative AI guide
    ("procedural", ["genai#s09~must not input personal information", "genai#s12~sensitive or personal information"],
     "Can public servants enter personal information into publicly available online generative AI tools?",
     "Les fonctionnaires peuvent-ils saisir des renseignements personnels dans des outils d’IA générative accessibles au public en ligne?"),
    ("scenario", ["genai#s08", "genai#s24~must comply with the Directive on Automated"],
     "When does the Directive on Automated Decision-Making apply to generative AI systems?",
     "Quand la Directive sur la prise de décisions automatisée s’applique-t-elle aux systèmes d’IA générative?"),
    ("procedural", ["genai#s12~chief security officer"],
     "Whose approval is needed before using generative AI with protected or other sensitive information?",
     "De qui faut-il obtenir l’approbation avant d’utiliser l’IA générative avec des renseignements protégés ou d’autres renseignements de nature délicate?"),
    ("factoid", ["genai#s05~higher-risk uses"],
     "What are examples of higher-risk uses of generative AI in federal institutions?",
     "Quels sont des exemples d’utilisations à risque plus élevé de l’IA générative dans les institutions fédérales?"),
    ("scenario", ["genai#s24~recommend, make or interpret policy"],
     "Can I use generative AI tools to recommend or interpret policy during policy development?",
     "Puis-je utiliser des outils d’IA générative pour recommander ou interpréter des politiques pendant l’élaboration de politiques?"),
    ("scenario", ["genai#s24~summarize information for your director"],
     "If I use a generative AI tool to summarize information for my director before a meeting, what should I disclose?",
     "Si j’utilise un outil d’IA générative pour résumer de l’information pour mon directeur avant une réunion, que dois-je divulguer?"),
    # ---------------------------------------------------------------- Privacy / Service and Digital
    ("factoid", ["ppp:6.2", "ppp:6.1"],
     "Does the Policy on Privacy Protection apply to the Bank of Canada?",
     "La Politique sur la protection de la vie privée s’applique-t-elle à la Banque du Canada?"),
    ("procedural", ["ppp:4.2.8", "genai#s09~Privacy Impact Assessment is needed"],
     "Who is responsible for making sure privacy impact assessments are developed and their summaries published?",
     "Qui est chargé de veiller à ce que les évaluations des facteurs relatifs à la vie privée soient élaborées et que leurs résumés soient publiés?"),
    ("procedural", ["dsd:4.3.1"],
     "Under the Directive on Service and Digital, what review board must the departmental CIO chair, and what does it approve?",
     "Selon la Directive sur les services et le numérique, quel conseil d’examen le DPI ministériel doit-il présider et qu’approuve-t-il?"),
]


def main() -> None:
    out = Path(__file__).with_name("questions.jsonl")
    rows = []
    for i, (qtype, expected, en, fr) in enumerate(PAIRS, 1):
        pid = f"p{i:02d}"
        rows.append({"id": f"{pid}-en", "pair": pid, "lang": "en", "type": qtype,
                     "question": en, "expected": expected})
        rows.append({"id": f"{pid}-fr", "pair": pid, "lang": "fr", "type": qtype,
                     "question": fr, "expected": expected})
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"wrote {len(rows)} questions ({len(PAIRS)} EN/FR pairs) -> {out.name}")


if __name__ == "__main__":
    main()
