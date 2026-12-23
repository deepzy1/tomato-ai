Act as a **Senior QA Engineer, Technical Writer, and UI/UX Document Designer**.

Inspect my existing Tomato AI Platform repository and running local application. Create a complete, accurate, beginner-friendly manual testing and learning guide based strictly on the actual implementation.

### 1. First inspect the project
- Explore the frontend, backend, APIs, database, Docker setup, configuration, tests, and documentation.
- Open and inspect the running application at `http://localhost:3000/`.
- Verify backend functionality using the actual available endpoints.
- Identify every implemented module, its purpose, navigation path, features, and current status.
- Refer to actual source files and implementation. **Never invent features, buttons, URLs, test data, or expected results.**
- If something cannot be verified, clearly mark it as "Requires Verification".

### 2. Create the documentation
Cover every implemented module, including Dashboard, API Playground, Providers & Routing, Semantic Cache, Teams, API Keys, Budgets, Prompt Registry, Evaluations, AI Agents, Request Traces, System Health, Guardrails, Audit Logs, Architecture, API Contracts, Bonus Labs, and Settings.

For each module, explain:
- What it does and why it exists.
- How it works in simple language.
- How I can manually test it, step by step.
- Exact test inputs and expected results.
- Positive, negative, and edge-case scenarios.
- How to verify the result and identify failures.

Also include important end-to-end workflows, demo preparation, security checks, automated testing commands, and hosting/deployment guidance.

### 3. Create a professional PDF experience

The PDFs must look like professionally designed product documentation, not plain exported text.

**Visual direction:**
- Clean, modern, premium SaaS documentation style.
- White background with Tomato AI red as the primary accent.
- Dark navy headings and subtle light-grey section backgrounds.
- Use an excellent readable font combination, such as Inter for body text and a suitable bold heading font.
- Clear typography hierarchy:
  - Main cover title: 30–36 pt.
  - Major headings: 22–26 pt.
  - Section headings: 16–19 pt.
  - Body text: 11–12 pt.
  - Captions and metadata: 9–10 pt.
- Comfortable line spacing, margins, whitespace, and consistent alignment.
- Beautiful cover pages, table of contents, page numbers, headers, footers, section dividers, tables, and checkboxes.
- Use tasteful diagrams, workflow illustrations, and screenshots from the actual application wherever useful.
- Avoid crowded pages, tiny fonts, excessive colours, and unnecessary decoration.
- Ensure tables fit within page boundaries and text never overlaps or gets cut off.

### 4. Deliverables

Create these files:

1. `Tomato_AI_Complete_Learning_Manual.pdf`
2. `Tomato_AI_Manual_QA_Test_Cases.pdf`
3. `Tomato_AI_Demo_Guide.pdf`
4. `Tomato_AI_Production_Deployment_Guide.pdf`
5. `Tomato_AI_Master_Test_Tracker.xlsx`

The Excel tracker should include test ID, module, scenario, priority, steps, expected result, actual result, status, and remarks.

### 5. Important restrictions
- Documentation and testing only. Do not modify application source code, redesign the platform, or change Docker configuration.
- Do not commit, push, or deploy anything.
- Never expose API keys, passwords, or `.env` contents.
- Do not claim a test passed unless it was actually executed.
- Keep verified facts separate from recommendations.

**Final requirement:** First show me a concise discovery report of what you found. Then create the documentation and provide the exact file paths. The guides must be detailed enough that I can understand the entire platform and manually test every feature without guessing.