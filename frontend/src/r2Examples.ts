/** Example questions for the Round-2 page: verbatim questions of the PUBLIC set (never the hidden set), a few
 *  per kind of question the problem statement describes. Clicking one only fills the question box. */
export interface R2ExampleGroup {
  title: string
  hint: string
  questions: { qid: string; text: string }[]
}

export const R2_EXAMPLES: R2ExampleGroup[] = [
  {
    title: "Count and compare",
    hint: "Counts, maxima and trends across Games",
    questions: [
      { qid: "r2-pub-006", text: "Which nation won the most wrestling gold medals at the 2024 Summer Olympics, and how many?" },
      { qid: "r2-pub-009", text: "Give the number of nations in the women's 800 metres at each Summer Olympics in the corpus and the editions with the most and fewest." },
      { qid: "r2-pub-033", text: "Which nation won the most rowing golds at the 2024 Summer Olympics, and how many?" },
    ],
  },
  {
    title: "Multi-hop",
    hint: "Several documents combined before answering",
    questions: [
      { qid: "r2-pub-019", text: "Who succeeded Angus King as governor of Maine, and whom had he himself succeeded in that office?" },
      { qid: "r2-pub-005", text: "Which Ron Howard-directed films that have their own article in the corpus were released before 1995? Give title and year." },
      { qid: "r2-pub-002", text: "According to the corpus, which fencers won the same individual Olympic event at more than one Games, and in which years?" },
    ],
  },
  {
    title: "Temporal changes",
    hint: "Original, revised and current facts",
    questions: [
      { qid: "r2-pub-042", text: "Where was the LA 2028 women's omnium originally planned to take place, and where was it actually held?" },
      { qid: "r2-pub-044", text: "As of July 2, 2028, what was the final venue assignment for the women's omnium?" },
      { qid: "r2-pub-040", text: "Who was the officially confirmed bronze medalist in the LA 2028 men's 100 metres, and when did that result become effective?" },
    ],
  },
  {
    title: "Conflicting sources",
    hint: "Provisional claims against official decisions",
    questions: [
      { qid: "r2-pub-047", text: "Why does a July 28 newsletter report 42 competitors, while the event article says 40?" },
      { qid: "r2-pub-041", text: "A blog published on July 24 lists Bouchardy third. Does that supersede the athletics jury's result? Explain." },
      { qid: "r2-pub-050", text: "Does the absence of a central operations-log entry prove that no equipment pause happened?" },
    ],
  },
  {
    title: "Partly or not in the corpus",
    hint: "Unknown is not negative: partial or not_in_corpus",
    questions: [
      { qid: "r2-pub-028", text: "Who won the women's 4 × 100 metres relay at the 2028 Summer Olympics?" },
      { qid: "r2-pub-031", text: "What was the box-office gross of the 1985 film Cocoon?" },
      { qid: "r2-pub-046", text: "Which two athletes registered but did not start the LA 2028 women's 10 metre air pistol?" },
      { qid: "r2-pub-049", text: "Exactly how long was the officially confirmed equipment stoppage in LA 2028 women's individual archery?" },
    ],
  },
]
