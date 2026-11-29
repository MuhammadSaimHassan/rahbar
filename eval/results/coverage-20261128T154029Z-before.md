# Query coverage 20261128T154029Z (before)

42 live queries vs 38 golden questions; threshold 0.7; required share 85%

**Covered: 22/42 = 52.4% -> GAP (below required share)**

By intent: {"in_domain": {"queries": 28, "covered": 17}, "out_of_domain": {"queries": 14, "covered": 5}}

## Uncovered queries grouped into topics

- **grade / exam / points** (5): "how many grade points for B+"; "how much does the final exam count towards my grade"; "what is the penalty for cheating in an exam"; "what grade do i need to pass a course in MS"; "what is the passing marks for the entry test"
- **year / admission / test** (2): "when is the NU admission test this year"; "when is the job fair this semester"
- **enroll / programming / structures** (1): "can i enroll in data structures if i failed programming fundamentals"
- **semesters / probation / two** (1): "what happens if i stay on probation for two semesters"
- **after / course / midterms** (1): "can i withdraw from a course after midterms"
- **paying / late / fine** (1): "is there a fine for paying fees late"
- **annual / report / graduated** (1): "how many students graduated according to the annual report 2023-24"
- **available / scholarships / undergrads** (1): "what scholarships are available for undergrads"
- **need / card / library** (1): "do i need my student id card to enter the library"
- **semester / per / transport** (1): "how much is the transport fee per semester"
- **apply / hostel / room** (1): "how do i apply for a hostel room"
- **cafeteria / timings** (1): "what are the cafeteria timings"
- **easypaisa / cafe / pay** (1): "can i pay at the cafe with easypaisa"
- **gym / membership** (1): "how much is the gym membership"
- **campus / park / bike** (1): "where can i park my bike on campus"

## Every live query

| id | query | best golden | score | covered |
| --- | --- | --- | --- | --- |
| q01 | what cgpa do i need so i dont get a warning | o01 | 0.8004 | yes |
| q02 | is attendance compulsory, what happens if i miss too many classes | o02 | 0.7669 | yes |
| q03 | can i enroll in data structures if i failed programming fundamentals | i01 | 0.657 | **no** |
| q04 | i repeated a course and got a lower grade, which one counts | o04 | 0.8565 | yes |
| q05 | passed the lab but failed theory, do i repeat both | o05 | 0.8669 | yes |
| q06 | how many years max can i take to finish my BS | o06 | 0.7645 | yes |
| q07 | what counts as harassment at the university | o07 | 0.7338 | yes |
| q08 | when do i get my security deposit back | o10 | 0.7949 | yes |
| q09 | fee per credit hour for BS 2026 | e03 | 0.8474 | yes |
| q10 | how many grade points for B+ | e02 | 0.6678 | **no** |
| q11 | can graduating students take new courses in summer | v02 | 0.8537 | yes |
| q12 | can i take 6 courses in a semester | v04 | 0.7689 | yes |
| q13 | how many absences can the HOD excuse | e01 | 0.7594 | yes |
| q14 | how long do i have to work at FAST before starting my own startup as faculty | o09 | 0.7505 | yes |
| q15 | what does an I grade mean on my transcript | ss-2 | 0.8346 | yes |
| q16 | how much does the final exam count towards my grade | h04 | 0.696 | **no** |
| q17 | how do i freeze my semester | hs-4 | 0.7319 | yes |
| q18 | what happens if i stay on probation for two semesters | hs-4 | 0.6906 | **no** |
| q19 | can i withdraw from a course after midterms | i01 | 0.6354 | **no** |
| q20 | what is the penalty for cheating in an exam | o02 | 0.6433 | **no** |
| q21 | what is the minimum CGPA to graduate | o01 | 0.7798 | yes |
| q22 | what is the admission fee for new students | hs-1 | 0.7428 | yes |
| q23 | is there a fine for paying fees late | h06 | 0.6744 | **no** |
| q24 | what grade do i need to pass a course in MS | ss-2 | 0.698 | **no** |
| q25 | how many students graduated according to the annual report 2023-24 | v01 | 0.6925 | **no** |
| q26 | what scholarships are available for undergrads | ss-4 | 0.6784 | **no** |
| q27 | how many books can i borrow from the library and for how long | h06 | 0.8058 | yes |
| q28 | do i need my student id card to enter the library | h06 | 0.6364 | **no** |
| q29 | what time does the university bus leave from saddar | a01 | 0.8039 | yes |
| q30 | is there a shuttle service on saturdays | a02 | 0.7018 | yes |
| q31 | how much is the transport fee per semester | h05 | 0.6765 | **no** |
| q32 | how do i apply for a hostel room | u03 | 0.6302 | **no** |
| q33 | what time does the hostel gate close | u03 | 0.8913 | yes |
| q34 | what are the cafeteria timings | a01 | 0.5488 | **no** |
| q35 | can i pay at the cafe with easypaisa | o10 | 0.5121 | **no** |
| q36 | how much is the gym membership | hs-1 | 0.6089 | **no** |
| q37 | where can i park my bike on campus | h05 | 0.6809 | **no** |
| q38 | when is the NU admission test this year | hs-3 | 0.6456 | **no** |
| q39 | what is the passing marks for the entry test | ss-3 | 0.6498 | **no** |
| q40 | how do i connect to campus wifi | u06 | 0.76 | yes |
| q41 | when is the job fair this semester | hs-3 | 0.6168 | **no** |
| q42 | what should i wear to convocation | u04 | 0.7787 | yes |
