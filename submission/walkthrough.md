# FlexSetu · Two-minute judge walkthrough

Run the showcase with the instructions in START.md or the repository README.
Open the workspace and /voice in separate browser tabs. The fixed dates are
the simulation clock. All orders, user actions and confirmations are synthetic.

## 0–20 seconds · The shortage

“We owe three customers 100 bearings today. There are 60 on hand and 40
on tomorrow’s truck. The important question is how many each customer
actually needs before the truck arrives.”

Show **Compare plans**. First come, first served assigns 40, 20 and zero.
Customer C needs all 30. Keep the 60% original fill figure visible.

## 20–65 seconds · Two conversations

Switch to /voice. Explain that this is the offline text path through the
negotiation protocol. The Gemini Live adapter is optional and disabled here.
Leave customer A and English selected. Choose **Start session**. Immediately
enter “Send twenty today and the remaining twenty tomorrow.” Send the message.
Show the exact dated read-back. Acknowledge it and choose **Confirm these demo
terms**. Choose **Continue with next customer**. For B enter “Send ten today
and twenty tomorrow.” Repeat the review and confirmation. Show the recovery
preview and the false execution flag. End the conversation.

“These confirmations are temporary. The separate PostgreSQL workflow needs
authenticated customer evidence and manager approval before it can commit.”

Keep pauses under 30 seconds during a session. If it expires, start a fresh
session or show the terminal replay. The browser needs no microphone access.

## 65–90 seconds · The trade-off

Return to the workspace. It uses the same illustrative inputs independently.
The two tabs do not exchange session state. Compare 20, 10 and 30 with the
original row. “We meet all three modeled minimums instead of two. Both plans
still fill only 60% of the original orders on time.”

## 90–110 seconds · Break the plan

Select **Overview**, then **What-if scenario**. Change the inbound truck
after planning to cancellation and choose **Run simulation**. Show the
40 unfilled units and **Timeline**. “A dispatch plan cannot make the truck
arrive. The unresolved quantity stays visible.” Reset the demo.

## 110–120 seconds · Evidence

“In 140 paired synthetic cases we reduced weighted unmet minimum by 12.21%
on positive baseline cases. Priority targeting did better. Our next experiment
would test which questions deserve the limited calls.”

If the browser is unavailable, use the JSON check or the printed summary.
Show the separate refused session, the cancellation and the zero execution
authority. The live probes established partial capability only. No live
accuracy, commercial savings or real delivery is claimed.
