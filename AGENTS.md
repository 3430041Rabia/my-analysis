Never modify anything in data/raw/.
After every filter, merge or drop, print the number of rows and the reason.
Every number in a write-up comes from a file in results/; name the script that made it.
Follow plan.md. Ask before changing anything in it, and list every analysis choice you make.
Fix random seeds, and log the prompt, output and model name of every model call.
No causal claims unless the design supports them. Say 'I am not sure' when you are not.
Run Python only with `uv run python`; never install packages outside the project environment.