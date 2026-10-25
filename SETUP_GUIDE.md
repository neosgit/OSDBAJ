# Setup Guide for Non-Technical Users

Follow these steps to deploy the link checker using only the GitHub Web UI[cite: 1].

1. Create a free GitHub account if you don't already have one[cite: 1].
2. Create a **New repository**: Mark it as **Private** and check the box to add a **README**[cite: 1].
3. Click **Add file** → **Upload files**. Drag and drop all the files from this folder into the repository. 
   *(Note: The `.github` folder is hidden on some operating systems. If you cannot upload it, use **Add file → Create new file**, type `.github/workflows/link-check.yml` for the name, and paste the code manually)*[cite: 1].
4. Navigate to the **Actions** tab at the top of your repository. Click the button to enable workflows if prompted, select the **Daily Apply Link Checker** workflow on the left, and click **Run workflow** once to generate the baseline[cite: 1].
5. You're done! The checker will run daily and email you a GitHub Issue automatically if there are dead links to review[cite: 1]. 

**Troubleshooting:** If the run fails, open the failed run in the Actions tab and copy the log tail[cite: 1].