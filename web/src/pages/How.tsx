export const How = () => (
  <article>
    <h1>How it works</h1>
    <h2>1. Rate every team</h2>
    <p>Each morning the model rates offense, defense and pace for every Division I team, adjusted for who they played and where. Early in the season it leans on last year, returning players, transfers and recruiting.</p>
    <h2>2. Predict the score</h2>
    <p>It adds home court, travel and rest, recent form, shooting luck and missing regulars, then plays each game 10,000 times on the computer. The score, the win chance and the ranges all come from those same 10,000 games.</p>
    <h2>3. Compare with the betting line</h2>
    <p>Only after the score is set does it look at the line. A spread is suggested when the estimated chance to cover beats 52.4%, the break-even point at −110. That chance is learned from how past disagreements with the line turned out. The line never changes the predicted score.</p>
    <h2>4. Predict each player</h2>
    <p>For every player it estimates minutes first, so that each team's expected minutes add up to 200. Then it estimates shots, scoring efficiency, rebounds and assists per minute, and adjusts for pace, the opponent and missing teammates. These lines do not change the predicted score.</p>
    <h2>5. Keep an honest record</h2>
    <p>Predictions are saved before tip-off and never edited. A suggestion is graded at the line it was first made at, even if the line moves. Past-season tests only use what was known before each game, and are always kept apart from live results.</p>
    <h2>What it cannot do</h2>
    <ul>
      <li>It reads official availability reports from only three conferences: Sun Belt, Missouri Valley and Mountain West. For everyone else, it only notices regulars who missed their team's last game.</li>
      <li>It does not predict games against teams outside Division I.</li>
      <li>It has not proven that it can make money. In past tests the last betting line was more accurate, and suggestions lost a little against it.</li>
    </ul>
  </article>
);
