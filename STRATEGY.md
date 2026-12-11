# Hunter Strategy

Hunter is the product's name, and the name of the repository that builds it.

## Vision

<!-- vision: author-approved 2026-12-08 -->

Hunter exists so that a person looking for work has a private copilot that finds the right jobs, prepares them for every step, and shows how the search is going.
It serves one job seeker at a time, with their own data on a computer they trust, and anyone they share it with gets the same deal.
It takes job postings, LinkedIn alert emails, jobs the person finds themselves, their master CV and their interview material, and turns them into fewer, better applications, and into interviews and offers they walk into prepared.
It owns exactly one thing: the person's private job search, from the first posting it finds to the offer they accept.

### Effort goes only where the fit is real

Every job, wherever it comes from, gets a score against the person's own profiles before anything else happens, and the best-matching profile wins.
Below the score needed to apply (75 by default), the tool gives no way to apply, with one exception: a confirmed referral, with a one-line reason that is saved and shown in the weekly summary.
An introduction from someone inside the company beats a cold application, and it counts only once it is confirmed, not just because the person knows someone there.
The tool keeps a map of who the person knows at each company and suggests whom to ask for an introduction.
A new job source is welcome when it is official and polite and goes through the same score; the score, not a short list of sources, keeps the search from turning into a numbers game.
The number that matters is how many applications get a first call from the company, for each type of role; a feature earns its place by improving that number or by saving the person time.

### The tool does the work, the person makes the calls

Finding jobs, scoring them, tracking deadlines, closing dead ones and writing drafts happen on their own, without being asked.
For jobs that pass the score, the tool can write the tailored CV and cover note before the person decides, so the decision shows the finished case.
The person decides with one tap, as many as they want to take that day, and the home screen shows how the search is going, not a to-do list to empty.
Everything that is waiting has a date; anything late shows as stuck with the next step ready, and anything dead closes itself.
The tool may check other sources on its own, such as company replies in Gmail or interview invites in the calendar, as long as each access is read-only and limited to the job search.
Before every interview, the tool prepares the person from their own stories and offers a spoken practice interview for that company and role.
Practice interviews and real ones are scored with the same checklist, and recordings of real interviews show which weak spots to practice next.
When an offer arrives, a negotiation coach works from the actual terms and helps the person decide what to ask for.
The home screen's copilot shows cards drawn from the rules the tool already has, and every button leads to the screen and gate that already exist; it copies, opens or proposes, and never sends.

### Nothing goes out unless the person sends it

The tool never sends anything for the person: no application, message, follow-up or thank-you note.
It writes the draft, copies it, opens the company's official page, and may fill in the company's own form, but the person always presses Submit, and then the tool asks whether they sent it.
Everything a tailored CV or note claims must come from the master CV.
The model may suggest something the master CV implies but does not say; it is marked as a guess, and it goes into a CV only after the person confirms it and adds it to the master CV.
The tool never opens linkedin.com and never automates anything inside LinkedIn; LinkedIn comes in only through its alert emails and the person's official contacts export.
Every other source is read from public job boards, official APIs or the company's own site, never by logging in and never through scraping services.

### Private by default

Personal data stays on the computer where the person's copy runs, encrypted, and never goes into git.
Passwords and keys stay in the computer's secure storage (the Keychain on a Mac) and are never written into a file, a command or a log.
Gmail is read-only and limited to job alerts, notes the person emails to themselves, and replies about jobs in the search.
Emails are never saved, except offer emails, which are kept on the computer, encrypted, for the negotiation coach.
Only seven things may go to an online AI model, always with the person's own key: CV and job text for drafts, job text and the search profile to score the job, the interview bank's stories (with its questions and cases) and the job description to prepare an interview, interview text the person reviewed with names removed and chose to send, the live voice of a practice interview the person starts, and the person's own answers to the first five questions of the profile survey (what they want to do, want to avoid, are strong at, want to learn, and the level and titles they accept), so the model can propose their fit lists, and a question the person types in the home screen copilot, sent with a minimal summary of the search (counts, stages, days waiting, scores, job titles and profile titles) in which each job carries a label such as job A beside its company's public name and each contact is a label such as person 1, never notes, CV, emails, salary or the names of people.
With the survey answers, salary, currency, work modality and places never go, and neither does the master CV.
The survey answers go only after the person reviews, on one screen, exactly what leaves the computer and which company receives it.
The model proposes lists in the person's own words, each item must quote their answers or it is dropped, and the model never produces a number, such as a score, a percentage or a weight.
Nothing the model proposes is saved until the person chooses it, and writing the lists keeps the previous copy.
An online AI model may be Anthropic or another provider the person chooses per use with their own key; the choice screen always says which company receives which data.
The copilot's answer follows a fixed shape, the code drops any number or label that was not in the summary, labels become company and title only on the person's screen, and no conversation is kept.
Recordings of real interviews never leave the computer.
The phone reaches the app only through the person's private network (Tailscale), paired once with a QR code, never through the open internet.
The only thing that may ever be shared with other people is a set of anonymous counts with no company or person names, opt-in, and it never comes before one person's own search.

### No terminal, safe to share

Everything day to day works in the browser and on the phone, visual first, with no terminal after setup.
A loved one gets either their own copy, as an app they install, or their own account on the person's computer, reached through the private network, with separate data, key and Gmail.
No account can see another account's data, and nothing runs on a public server.
Windows and Linux are welcome for loved ones, as long as they keep the same protections.
Imports and updates never overwrite originals or the person's own edits, and a document that was sent is kept exactly as sent.

### Scope

It is not a bot that applies for you, not a website on someone else's server, not a LinkedIn tool, and not a recruiter's contact manager.
It does not push for more applications, streaks or quotas.
Its tests never use the internet, real passwords or real personal data.

A change fits when it puts effort where the fit and the introductions are, leaves the person as the only one who sends, keeps personal data on the computer it runs on, and makes the search clearer with fewer decisions.
A change should be pushed back on when it sends or submits anything for the person, lets a low-scoring job through without a confirmed referral, opens linkedin.com, saves emails other than offers, sends real interview recordings off the computer, puts an unconfirmed claim in a CV, lets one account see another's data, or turns the home screen back into a to-do list.
