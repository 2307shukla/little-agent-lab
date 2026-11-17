# Contributing to Little Agent Lab

Thank you for your interest in contributing to Little Agent Lab! While this is proprietary software, we welcome community contributions, bug reports, and improvements.

## Contribution Guidelines

### Types of Contributions We Accept

✅ **Bug Reports**
- Security vulnerabilities (report privately to abhijeet2807@gmail.com)
- Bugs in existing functionality
- Performance issues
- Documentation improvements

✅ **Bug Fixes**
- Patches for reported bugs
- Code quality improvements
- Performance optimizations
- Test improvements

✅ **Feature Suggestions**
- Suggestions for new features
- Enhancement ideas
- UX/UI improvements
- Documentation suggestions

❌ **We Cannot Accept**
- Complete rewrites of components
- Derivations or modified versions for redistribution
- Patches for use in commercial products
- Large architectural changes without prior discussion

## How to Report a Bug

1. **Check existing issues** - Avoid duplicates
2. **Create a detailed report** including:
   - What you expected to happen
   - What actually happened
   - Steps to reproduce
   - Your environment (OS, Docker version, models used)
   - Error messages or logs
3. **Report security issues privately**:
   Email: abhijeet2807@gmail.com
   Subject: "Security Issue - Little Agent Lab"

## How to Submit Code

### Before You Start

1. **For bug fixes**: Create an issue first to discuss the approach
2. **For features**: Email abhijeet2807@gmail.com to discuss ideas
3. **Review existing code** to match the style and patterns
4. **Sign the Contribution Agreement** (see below)

### Submission Process

1. **Fork the repository** (if permitted)
2. **Create a feature branch**: `git checkout -b fix/issue-name`
3. **Make your changes** with clear, descriptive commits
4. **Add tests** for any new functionality
5. **Follow code style** (see below)
6. **Submit a pull request** with:
   - Clear description of changes
   - Reference to any related issues
   - Testing done
   - Your name for attribution

### Code Style

- Follow existing patterns in the codebase
- Use meaningful variable and function names
- Include comments for complex logic
- Run tests before submitting: `python -m pytest -q tests`
- Ensure all 270+ tests pass

### Commit Messages

Format:
```
Brief description (under 70 characters)

Longer explanation if needed.
Reference: #issue-number (if applicable)
```

Example:
```
Fix analytics query performance issue

The analytics overview endpoint was running full table scans
instead of using existing indexes. Added proper indexing
and optimized the query to reduce response time by 50%.

Reference: #42
```

## Contributor Attribution

### How Your Contributions Will Be Credited

**In the Code:**
```
# Contributed by: John Doe <john@example.com>
# Fix for: Issue #42
# Date: 2026-11-18
```

**In Commits:**
```
Co-Authored-By: John Doe <john@example.com>
```

**In CHANGELOG:**
```
## Contributors
- John Doe: Bug fix for analytics query performance
```

**In README:**
Significant contributors will be listed in a contributors section.

### Copyright & Ownership

**Important**: By submitting code, you understand that:

1. You retain copyright to your work
2. You grant Little Agent Lab a perpetual, non-exclusive license to use your work
3. Your contribution becomes part of proprietary software
4. Your contribution will be credited with attribution
5. Your work will not be open-sourced or redistributed

### Contributor License Agreement

By submitting a contribution, you agree to:

```
I certify that:

1. The contribution is my original work
2. I have the right to grant these rights
3. The contribution does not violate any third-party rights
4. I am not claiming any ownership beyond proper attribution
5. I grant Little Agent Lab a perpetual, non-exclusive license
   to use, modify, and distribute my contribution
6. I understand my contribution becomes part of proprietary software
7. I will receive credit through proper attribution
```

**To Accept These Terms:**

Include in your pull request:
```
I agree to the Contributor License Agreement
Signed: John Doe
Date: 2026-11-18
```

## Review Process

1. **Initial Review** (1-2 days)
   - Code quality check
   - Testing verification
   - License agreement check

2. **Technical Review** (2-5 days)
   - Architecture review
   - Security check
   - Performance review

3. **Final Decision**
   - Accepted: Merged with attribution
   - Requested Changes: Feedback provided
   - Declined: Explanation given

## Conduct

We expect all contributors to:

- Be respectful and constructive
- Welcome diverse perspectives
- Focus on the code, not the person
- Report issues privately if they're sensitive
- Respect the proprietary nature of the software

Disruptive behavior may result in contributor removal.

## Support

**Have questions?**
Email: abhijeet2807@gmail.com

**Found a security issue?**
Email: abhijeet2807@gmail.com
Subject: "Security Issue - Little Agent Lab"

**Documentation help?**
Open a GitHub issue with the `documentation` label

## License Reminder

By contributing, you acknowledge that:
- Little Agent Lab is proprietary software
- Your contribution becomes part of proprietary software
- The software includes anti-piracy and copyright protection
- Commercial redistribution is prohibited
- Proper attribution will be maintained

---

**Thank you for contributing to making Little Agent Lab better!**

Last Updated: 2026-11-18
