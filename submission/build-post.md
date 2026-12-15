# What a 60% fill rate hid when we built FlexSetu

We started with a small shortage. Three customers ordered 40, 30 and 30 bearings. The warehouse had 60. Shipping in order would leave the third customer with zero.

Then we asked a different question. How many bearings does each customer actually need today?

In our synthetic demo, A could take 20 today and B could take 10. C needed all 30. The solver found a way to meet all three minimums. The original on-time fill rate was still 60%. We had learned something useful without finding a single extra bearing.

That distinction shaped FlexSetu, our project for Build with Google Gemini. We used Google ADK for a Gemini Live adapter and kept the allocation math in OR-Tools. A simulated truck cancellation in SimPy makes the limit obvious. The screen still shows 40 missing units. The voice tools have no power to approve an order change.

One test caught a surprisingly easy mistake. “30 tomorrow, 10 today” could reverse the quantities in our offline parser. For an unsupported word order, it now asks for clarification.

The wider experiment challenged our approach too. Across 140 synthetic cases, our question scorer reduced weighted unmet minimum by 12.21% against the recorded-information optimizer on positive baseline cases. Simply asking by priority did better. That gives us a concrete question for a new experiment. When is it worth modeling the value of a conversation?

The local demo uses typed replay. Our live probes showed speech input, structured extraction and audio output, with full conversation completion still open. We built this with synthetic data, no sponsored hosting and ₹0 in additional personal spending.

Try the shortage and cancel the truck. The code and measurements are at https://github.com/AaryaMody1301/FlexSetu.

#BuildWithGemini #OperationsResearch #SupplyChain
