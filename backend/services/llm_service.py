"""
LLM service for generating human-readable error explanations using Google Gemini API.
"""

import os
from typing import Dict, Any, Optional
import logging
import json
import warnings
from pathlib import Path
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# Explicitly load .env file from backend directory
backend_dir = Path(__file__).parent.parent
env_file = backend_dir / ".env"
if env_file.exists():
    load_dotenv(dotenv_path=env_file, override=True)
else:
    load_dotenv(override=True)

# Suppress deprecation warning for google.generativeai
warnings.filterwarnings('ignore', category=FutureWarning, module='google.generativeai')

# Try new google.genai first, fallback to deprecated google.generativeai
try:
    import google.genai as genai_new
    USE_NEW_API = True
    genai = genai_new
    logger.info("Using google.genai (new API)")
except ImportError:
    try:
        import google.generativeai as genai
        USE_NEW_API = False
        logger.info("Using google.generativeai (will upgrade to google.genai in future)")
    except ImportError:
        genai = None
        USE_NEW_API = None
        logger.error("Neither google.genai nor google.generativeai is installed")


class LLMService:
    """Service for interacting with Google Gemini API."""
    
    def __init__(self):
        self.use_new_api = False
        if genai is None:
            logger.error("Google Gemini API packages not available")
            self.model = None
            self.api_key = None
            self.client = None
            self.model_name = None
            return
            
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            logger.warning("GEMINI_API_KEY not found in environment variables")
            self.model = None
            self.api_key = None
            self.client = None
            self.model_name = None
            return
        
        try:
            if USE_NEW_API:
                # New API: use Client (if available)
                try:
                    self.client = genai.Client(api_key=api_key)
                    # Use gemini-2.5-flash (latest available model)
                    self.model_name = 'models/gemini-2.5-flash'
                    logger.info("Using google.genai with gemini-2.5-flash model")
                    self.model = None  # Model is accessed via client in new API
                    self.use_new_api = True
                except Exception as e:
                    logger.warning(f"New API initialization failed: {e}, falling back to old API")
                    # Fallback to old API
                    try:
                        import google.generativeai as genai_old
                        genai_old.configure(api_key=api_key)
                        self.model = genai_old.GenerativeModel('gemini-pro')
                        logger.info("Using gemini-pro model (old API)")
                    except Exception as e2:
                        logger.error(f"Old API also failed: {e2}")
                        self.model = None
                    self.client = None
                    self.model_name = None
                    self.use_new_api = False
            else:
                # Old API: use configure (still works, just deprecated)
                try:
                    import google.generativeai as genai_old
                    genai_old.configure(api_key=api_key)
                    self.model = genai_old.GenerativeModel('gemini-pro')
                    logger.info("Using gemini-pro model (old API)")
                except Exception as e:
                    logger.warning(f"Failed to initialize old API model: {e}")
                    self.model = None
                self.client = None
                self.model_name = None
                self.use_new_api = False
            self.api_key = api_key
        except Exception as e:
            logger.error(f"Failed to configure Gemini API: {e}", exc_info=True)
            self.model = None
            self.client = None
            self.api_key = None
            self.model_name = None
            self.use_new_api = False
    
    def is_available(self) -> bool:
        """Check if LLM service is available and ready to use."""
        if self.use_new_api:
            return self.client is not None
        else:
            return self.model is not None
    
    def generate_explanation(
        self,
        language: str,
        code: str,
        compile_errors: Dict[str, Any],
        runtime_errors: Dict[str, Any],
        output_analysis: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Generate human-readable explanation using Gemini API.
        
        Args:
            language: Programming language (C or Java)
            code: Original source code
            compile_errors: Compilation error information
            runtime_errors: Runtime error information
            output_analysis: Output comparison analysis
            
        Returns:
            Dictionary with LLM-generated explanation
        """
        try:
            # Check if model/client is available
            if not self.is_available():
                error_msg = "LLM service not initialized. "
                if not self.api_key:
                    error_msg += "GEMINI_API_KEY not found in environment variables. "
                    error_msg += "Please check your .env file in the backend directory."
                elif self.use_new_api and not self.client:
                    error_msg += "Gemini client failed to initialize. "
                    error_msg += "Please check your GEMINI_API_KEY and restart the backend server."
                elif not self.use_new_api and not self.model:
                    error_msg += "Gemini model failed to initialize. "
                    error_msg += "Please check your GEMINI_API_KEY and restart the backend server."
                raise ValueError(error_msg)
            
            # Build prompt
            prompt = self._build_prompt(
                language, code, compile_errors, runtime_errors, output_analysis
            )
            
            # Generate response based on API version
            if self.use_new_api and self.client:
                # New API: use client.models.generate_content
                try:
                    response = self.client.models.generate_content(
                        model=self.model_name,
                        contents=prompt
                    )
                    # Extract text from new API response
                    response_text = None
                    if hasattr(response, 'text'):
                        response_text = response.text
                    elif hasattr(response, 'candidates') and len(response.candidates) > 0:
                        candidate = response.candidates[0]
                        if hasattr(candidate, 'content'):
                            if hasattr(candidate.content, 'parts'):
                                response_text = ''.join([part.text for part in candidate.content.parts if hasattr(part, 'text')])
                            elif hasattr(candidate.content, 'text'):
                                response_text = candidate.content.text
                        elif hasattr(candidate, 'text'):
                            response_text = candidate.text
                    
                    if not response_text:
                        # Try to get text from response directly
                        response_text = str(response)
                        logger.warning(f"Could not extract text from response, using string representation")
                        
                except Exception as e:
                    logger.error(f"New API call failed: {e}", exc_info=True)
                    raise
            else:
                # Old API: use model.generate_content (still works, just deprecated)
                if not self.model:
                    raise ValueError("LLM model not initialized")
                    
                response = self.model.generate_content(prompt)
                
                # Extract text from response (handle different response formats)
                response_text = None
                if hasattr(response, 'text'):
                    response_text = response.text
                elif hasattr(response, 'candidates') and len(response.candidates) > 0:
                    candidate = response.candidates[0]
                    if hasattr(candidate, 'content'):
                        if hasattr(candidate.content, 'parts'):
                            response_text = ''.join([part.text for part in candidate.content.parts if hasattr(part, 'text')])
                        elif hasattr(candidate.content, 'text'):
                            response_text = candidate.content.text
                    elif hasattr(candidate, 'text'):
                        response_text = candidate.text
            
            if not response_text:
                logger.error(f"No text content in LLM response. Response object: {response}")
                raise ValueError("No text content in LLM response")
            
            logger.info(f"LLM response received, length: {len(response_text)} characters")
            
            # Log the full response for debugging (first 2000 chars)
            logger.debug(f"LLM response preview: {response_text[:2000]}")
            
            # Parse response
            explanation = self._parse_response(response_text)
            
            # Validate that we have explanations for all errors
            if compile_errors.get("errors") and explanation.get("cause"):
                num_errors = len(compile_errors["errors"])
                cause_text = explanation["cause"]
                
                # Count explanation points (lines starting with • or Line or numbers)
                import re
                explanation_points = re.findall(r'(?:^|\n)(?:•|Line\s+\d+:|^\d+\.)', cause_text, re.MULTILINE)
                num_explanations = len(explanation_points)
                
                logger.info(f"Found {num_errors} errors, {num_explanations} explanation points in response")
                
                if num_explanations < num_errors:
                    logger.warning(f"WARNING: Only {num_explanations} explanation points found for {num_errors} errors. Some explanations may be missing!")
                    # Try to extract more explanation points from the response
                    # Look for any line that mentions a line number
                    line_mentions = re.findall(r'Line\s+\d+', cause_text, re.IGNORECASE)
                    logger.debug(f"Found {len(line_mentions)} line number mentions in explanation")
            
            # Log parsed explanation to verify completeness
            if explanation.get("cause"):
                cause_lines = [l for l in explanation["cause"].split('\n') if l.strip()]
                logger.info(f"Parsed explanation has {len(cause_lines)} non-empty lines in cause field")
                logger.debug(f"Cause preview (first 1000 chars): {explanation['cause'][:1000]}")
            
            return explanation
            
        except Exception as e:
            logger.error(f"Error generating LLM explanation: {e}", exc_info=True)
            # Return fallback explanation with more context
            error_msg = str(e).lower()
            
            # Provide a helpful fallback based on error type
            if "not initialized" in error_msg or "api_key" in error_msg or "gemini_api_key" in error_msg:
                cause_msg = "LLM service not initialized. Please check your GEMINI_API_KEY configuration in the backend/.env file and restart the backend server."
            elif "api key" in error_msg or "invalid" in error_msg or "401" in error_msg or "403" in error_msg:
                cause_msg = "Invalid or unauthorized API key. Please verify your GEMINI_API_KEY at https://makersuite.google.com/app/apikey and restart the backend server."
            elif "quota" in error_msg or "429" in error_msg:
                cause_msg = "API quota exceeded. Please check your Gemini API usage limits."
            elif "timeout" in error_msg:
                cause_msg = "Request timed out. The LLM service took too long to respond. Please try again."
            elif "network" in error_msg or "connection" in error_msg:
                cause_msg = "Network error. Please check your internet connection and try again."
            else:
                cause_msg = f"LLM service error: {str(e)}. Please check backend logs for details."
            
            return {
                "summary": "Unable to generate AI explanation. Please review the error messages below.",
                "cause": cause_msg,
                "fix": "To fix: 1) Verify GEMINI_API_KEY in backend/.env file, 2) Run 'python check_api_key.py' to diagnose, 3) Restart the backend server. Check the compilation errors above and review your code.",
                "corrected_code": None
            }
    
    def _build_prompt(
        self,
        language: str,
        code: str,
        compile_errors: Dict[str, Any],
        runtime_errors: Dict[str, Any],
        output_analysis: Dict[str, Any]
    ) -> str:
        """Build the prompt for the LLM."""
        
        prompt = f"""You are an expert {language} programming tutor. Analyze the following code and errors, then provide a clear, structured, point-by-point explanation.

**CRITICAL INSTRUCTIONS - READ CAREFULLY**:
1. The code below has COMPILATION ERRORS - it will NOT compile as-is
2. The compiler output might be INCOMPLETE (it often stops after the first few fatal errors).
3. You MUST perform a FULL STATIC ANALYSIS of the code to find ALL errors (syntax, typos, missing semicolons/braces, logical errors), even those not listed in the "Compilation Errors" section.
4. You MUST provide corrected_code that FIXES ALL ERRORS (both reported and unreported).
5. Do NOT return the original code unchanged - it has errors!
6. The corrected_code MUST be functionally different from the original code
7. Apply ALL fixes needed to make the code compile successfully

**Source Code ({language}):**
```
{code}
```

**Reported Compilation Errors (Compiler Output):**
"""
        
        compile_error_list = []
        if compile_errors.get("errors") and len(compile_errors["errors"]) > 0:
            # Format errors properly with line numbers - include code context
            code_lines = code.split('\n')
            for idx, error in enumerate(compile_errors["errors"]):
                if isinstance(error, dict):
                    line = error.get("line")
                    msg = error.get("message", error.get("raw", str(error)))
                    
                    # If line number is None, try to infer from error message or use index
                    if line is None:
                        # Try to extract line number from error message
                        line_match = re.search(r'line\s+(\d+)|:(\d+):', str(msg), re.IGNORECASE)
                        if line_match:
                            line = int(line_match.group(1) or line_match.group(2))
                        else:
                            line = idx + 1  # Fallback to index-based line number
                    
                    # Get the actual code line for context
                    code_line = ""
                    if line and 1 <= line <= len(code_lines):
                        code_line = code_lines[line - 1].strip()
                    
                    if code_line:
                        compile_error_list.append({"line": line, "message": msg, "code": code_line})
                        prompt += f"Line {line}: {msg}\n   Code: {code_line}\n"
                    else:
                        compile_error_list.append({"line": line, "message": msg, "code": ""})
                        prompt += f"Line {line}: {msg}\n"
                else:
                    compile_error_list.append({"line": idx + 1, "message": str(error), "code": ""})
                    prompt += f"{str(error)}\n"
            
            num_compile_errors = len(compile_error_list)
            prompt += f"\n**NOTE**: The compiler reported {num_compile_errors} error(s) above, but MORE ERRORS likely exist.\n"
        else:
            prompt += "None (compilation successful)"
            num_compile_errors = 0
        
        prompt += "\n\n**Runtime Errors:**\n"
        runtime_error_list = []
        has_runtime_errors = False
        if runtime_errors and not runtime_errors.get("success"):
            if runtime_errors.get("error"):
                has_runtime_errors = True
                error_msg = runtime_errors['error']
                stderr = runtime_errors.get("stderr", "")
                runtime_error_list.append({"type": "Runtime Error", "message": error_msg, "details": stderr})
                prompt += f"Type: Runtime Error\n"
                prompt += f"Error: {error_msg}\n"
                if stderr:
                    prompt += f"Details: {stderr}\n"
            elif runtime_errors.get("stderr"):
                has_runtime_errors = True
                stderr = runtime_errors['stderr']
                runtime_error_list.append({"type": "Runtime Error", "message": stderr, "details": ""})
                prompt += f"Error: {stderr}\n"
        else:
            prompt += "None (execution successful or code did not run due to compilation errors)"
        
        num_runtime_errors = len(runtime_error_list)
        
        prompt += "\n\n**Output Analysis:**\n"
        if output_analysis.get("match") is True:
            prompt += "✓ Output matches expected result - Code runs perfectly!"
        elif output_analysis.get("match") is False:
            prompt += "✗ Output does NOT match expected result - Code doesn't run perfectly!\n\n"
            prompt += "**Expected vs Actual Output:**\n"
            if output_analysis.get("expected"):
                prompt += f"Expected Output: {output_analysis['expected']}\n"
            if output_analysis.get("actual"):
                prompt += f"Actual Output: {output_analysis['actual']}\n"
            
            # Add numeric difference if applicable
            if output_analysis.get("is_numeric") and output_analysis.get("numeric_difference"):
                diff = output_analysis['numeric_difference']
                prompt += f"\nNumeric Difference: Expected is {abs(diff)} {'more' if diff > 0 else 'less'} than actual output.\n"
            
            if output_analysis.get("difference"):
                diff = output_analysis['difference']
                if isinstance(diff, list):
                    prompt += "\nLine-by-line Differences:\n"
                    for d in diff[:5]:  # Limit to first 5 differences
                        if isinstance(d, dict):
                            prompt += f"  Line {d.get('line', '?')}: Expected '{d.get('expected')}' but got '{d.get('actual')}'\n"
                        else:
                            prompt += f"  {d}\n"
                else:
                    prompt += f"\nDifference: {diff}\n"
            
            prompt += "\n**IMPORTANT:** Analyze why the output doesn't match:\n"
            prompt += "1. Check if there's a logical error in the code\n"
            prompt += "2. Verify if the expected output is reasonable for the given input\n"
            prompt += "3. Check if the input data is being processed correctly\n"
            prompt += "4. Identify any calculation errors, off-by-one errors, or missing operations\n"
        else:
            prompt += "No expected output provided for comparison."
        
        prompt += f"""

**Your Task:**
Analyze the code and errors above, then provide a JSON response with the following structure:
{{
  "summary": "A brief one-sentence summary of the main issue",
  "all_errors": [
    {{
      "line": 1,
      "message": "Brief description of error",
      "explanation": "Detailed explanation of why it happened and how to fix it"
    }}
  ],
  "fix": "Step-by-step fix instructions:\nStep 1: First action to take\nStep 2: Second action to take\nStep 3: Third action to take\n(Continue with numbered steps)",
  "corrected_code": "The complete corrected version of the entire {language} code. Include the full code with ALL fixes applied. Escape newlines as \\n and quotes as \\" in the JSON string. NEVER use null - always provide the complete corrected code.",
  "additional_errors": [
    {{
      "line": 10,
      "message": "Missing semicolon detected by AI analysis"
    }}
  ]
}}

Note: 'additional_errors' should contain a list of objects for any errors YOU found that were NOT in the reported compiler errors list. If none, return empty list [].
'all_errors' should contain ALL errors (both reported and detected) with their explanations.

**IMPORTANT INSTRUCTIONS:**
1. **Error Explanations**: Provide a list of ALL errors found in 'all_errors'.
   - Include both reported compiler errors AND any additional errors you find.
   - For each error, provide the line number, a brief message, and a detailed explanation.
   
2. **Fix Section**: Keep this section SHORT. Just provide brief step-by-step instructions:
   - Step 1: What to change (one line)
   - Step 2: Where to change (one line)
   - Step 3: How to change (one line)
   
   Keep each step to one sentence maximum.

3. **Corrected Code**: 
   - **MANDATORY**: You MUST always provide the COMPLETE corrected code with ALL fixes applied
   - **CRITICAL**: The corrected_code MUST be DIFFERENT from the original code - you must actually fix the errors!
   - Include the full program code, not just snippets or changed lines
   - Ensure the corrected_code is valid {language} code that will compile and run correctly
   - Format as plain code (no markdown code blocks in the JSON string)
   - Escape newlines as \\n and quotes as \\" in the JSON string
   - If multiple errors exist, fix ALL of them in the corrected_code
   - If output mismatch: Fix the logical error so output matches expected result
   - **CRITICAL**: Never use null for corrected_code. Never return the original code unchanged. Always provide the full corrected code with ALL errors fixed.
   - **For Java specifically**: 
     * Fix missing brackets [] in method parameters (e.g., "String args" → "String[] args")
     * Add missing semicolons ; at end of statements (e.g., "int a = 10" → "int a = 10;")
     * Fix type mismatches (e.g., "int b = \"20\"" → "int b = 20" or "String b = \"20\";")
     * Add missing closing parentheses ) (e.g., "println(\"Sum\"" → "println(\"Sum\")")
     * Add missing opening braces {{ for loops (e.g., "for(...) System.out.println" → "for(...) {{ System.out.println }}")
     * Declare missing methods or remove calls to undeclared methods
     * Fix undefined variables (e.g., "return zero" → "return 0")
     * Fix return statements (e.g., "return zero" → "return 0")
   - **EXAMPLE - DO THIS**: 
     Original: "public static void main(String args) {{ int a = 10 int b = \"20\"; }}"
     Corrected: "public static void main(String[] args) {{ int a = 10; int b = 20; }}"
   - **EXAMPLE - DON'T DO THIS**: 
     Original: "public static void main(String args) {{ int a = 10 }}"
     Wrong Corrected: "public static void main(String args) {{ int a = 10 }}"
     (This is just the original code - it doesn't fix the missing semicolon!)

2. **Fix Section**: Keep this section SHORT. Just provide brief step-by-step instructions:
   - Step 1: What to change (one line)
   - Step 2: Where to change (one line)
   - Step 3: How to change (one line)
   
   Keep each step to one sentence maximum.

3. **Corrected Code**: 
   - **MANDATORY**: You MUST always provide the COMPLETE corrected code with ALL fixes applied
   - **CRITICAL**: The corrected_code MUST be DIFFERENT from the original code - you must actually fix the errors!
   - Include the full program code, not just snippets or changed lines
   - Ensure the corrected_code is valid {language} code that will compile and run correctly
   - Format as plain code (no markdown code blocks in the JSON string)
   - Escape newlines as \\n and quotes as \\" in the JSON string
   - If multiple errors exist, fix ALL of them in the corrected_code
   - If output mismatch: Fix the logical error so output matches expected result
   - **CRITICAL**: Never use null for corrected_code. Never return the original code unchanged. Always provide the full corrected code with ALL errors fixed.
   - **For Java specifically**: 
     * Fix missing brackets [] in method parameters (e.g., "String args" → "String[] args")
     * Add missing semicolons ; at end of statements (e.g., "int a = 10" → "int a = 10;")
     * Fix type mismatches (e.g., "int b = \"20\"" → "int b = 20" or "String b = \"20\";")
     * Add missing closing parentheses ) (e.g., "println(\"Sum\"" → "println(\"Sum\")")
     * Add missing opening braces {{ for loops (e.g., "for(...) System.out.println" → "for(...) {{ System.out.println }}")
     * Declare missing methods or remove calls to undeclared methods
     * Fix undefined variables (e.g., "return zero" → "return 0")
     * Fix return statements (e.g., "return zero" → "return 0")
   - **EXAMPLE - DO THIS**: 
     Original: "public static void main(String args) {{ int a = 10 int b = \"20\"; }}"
     Corrected: "public static void main(String[] args) {{ int a = 10; int b = 20; }}"
   - **EXAMPLE - DON'T DO THIS**: 
     Original: "public static void main(String args) {{ int a = 10 }}"
     Wrong Corrected: "public static void main(String args) {{ int a = 10 }}"
     (This is just the original code - it doesn't fix the missing semicolon!)
   - **For C specifically**: Fix missing semicolons, include statements, type mismatches, syntax errors, etc.
   - **EXAMPLE FOR JAVA - CORRECT FIXES**: 
     * Original: "public static void main(String args)" with error "missing []"
     * ✅ Corrected: "public static void main(String[] args)"
     * Original: "int a = 10" with error "missing semicolon"  
     * ✅ Corrected: "int a = 10;"
     * Original: "int b = \"20\"" with error "incompatible types"
     * ✅ Corrected: "int b = 20;" or "String b = \"20\";"
     * Original: "System.out.println(\"Sum\"" with error "missing closing parenthesis"
     * ✅ Corrected: "System.out.println(\"Sum\")"
     * Original: "return zero" with error "cannot find symbol"
     * ✅ Corrected: "return 0"
   - **EXAMPLE FOR JAVA - WRONG (DO NOT DO THIS)**: 
     * Original: "public static void main(String args) {{ int a = 10 }}"
     * ❌ WRONG Corrected: "public static void main(String args) {{ int a = 10 }}"
     * (This is just the original code - it doesn't fix the missing semicolon!)
     * ❌ WRONG: Adding blank lines but not fixing errors
     * ❌ WRONG: Removing comments but not fixing errors
     * ❌ WRONG: Reformatting but not fixing errors
   - The corrected_code must be the complete, working version that will compile without errors.
   - **VERIFY**: Before returning corrected_code, mentally check that it fixes ALL the compilation errors listed above.
   - **CRITICAL CHECK**: Compare your corrected_code character-by-character with the original. If they're functionally the same (ignoring blank lines and formatting), you haven't fixed the errors!

4. **For Output Mismatch (Logical Errors)**:
   - Analyze the code logic carefully
   - Check if calculations are correct
   - Verify if input is being read/processed correctly
   - Check for off-by-one errors, missing operations, or wrong operators
   - Provide corrected code that produces the expected output

5. **Be Specific and Brief**: 
   - Always mention line numbers where errors occur
   - Point to exact locations in the code
   - Keep explanations SHORT - maximum 1-2 sentences per error
   - Use point-wise format (bullet points or numbered list)
   - For EACH AND EVERY error listed above, clearly state: WHERE (line), WHY (reason), HOW TO FIX (solution)

**EXPLANATION FORMAT REQUIREMENTS - READ CAREFULLY:**
- The "cause" field is CRITICAL - it must have exactly ONE point per error
- **STEP 1**: Count how many errors are listed in the "Compilation Errors" section above
- **STEP 2**: Write exactly that many explanation points in the "cause" field
- **STEP 3**: Each point must be: "• Line X: [What error] - [Why]. [How to fix]."
- **STEP 4**: Verify: Count your explanation points - must equal the number of errors above

**EXAMPLE:**
If there are 3 errors:
- Error 1 at Line 1: Missing semicolon
- Error 2 at Line 3: Type mismatch  
- Error 3 at Line 5: Undeclared function

Then "cause" MUST have exactly 3 points (SHORT format):
"• Line 1: Missing semicolon - Statement not terminated. Add ';' at end."
"• Line 3: Type mismatch - String assigned to int. Remove quotes."
"• Line 5: Undeclared function - Function called but not defined. Remove call or define function."

**IMPORTANT**: Keep each point SHORT - maximum 1 sentence explaining what the error is, why it happened, and how to fix it. Do NOT write long explanations.

**DO NOT:**
- Skip any errors
- Combine multiple errors into one point
- Write fewer explanation points than there are errors
- Write long paragraphs - keep it short and point-wise

Focus on being concise and direct. Help the programmer understand quickly without lengthy explanations. If output doesn't match expected, treat it as a logical error and provide the corrected code.

**FINAL REMINDER - CRITICAL CHECKLIST BEFORE SUBMITTING**: 
1. **COUNT THE ERRORS**: Look at the "Compilation Errors" section above. Count how many errors are listed.
2. **WRITE EXPLANATIONS**: In your "cause" field, write exactly that many explanation points.
   - If there are 10 errors → write 10 points (one per error)
   - If there are 5 errors → write 5 points (one per error)
   - Each point format: "• Line X: [What error] - [Why]. [How to fix]."
3. **VERIFY BEFORE SUBMITTING**: Count your explanation points in "cause" - must equal the number of errors above.
4. **FIX ALL ERRORS**: Your corrected_code MUST fix ALL errors listed above.
5. **CHECK CORRECTED CODE**: The corrected_code MUST be different from the original code.

**EXAMPLE CHECK:**
- Errors listed: 10 errors
- Explanation points written: Must be exactly 10 points
- Each point must mention a line number from the errors above
- Each point must explain: what error, why it happened, how to fix

Do NOT submit your response until you have verified that the number of explanation points equals the number of errors!

**FINAL REMINDER**: 
- If there are compilation errors listed above, COUNT them and provide explanations for ALL of them
- Your 'cause' field MUST have the same number of explanation points as there are errors listed above
- If there are 10 errors, provide 10 explanation points. If there are 5 errors, provide 5 explanation points.
- Do NOT skip any errors - explain EVERY SINGLE ONE
- Your corrected_code MUST fix ALL of them
- The corrected_code MUST be different from the original code
- Do NOT return the original code unchanged - it has errors that need to be fixed!
- Verify your corrected_code addresses every error message listed above
"""
        
        return prompt
    
    def _parse_response(self, response_text: str) -> Dict[str, Any]:
        """Parse the LLM response into structured format."""
        try:
            # Try to extract JSON from response
            # Remove markdown code blocks if present
            text = response_text.strip()
            
            # Look for JSON code blocks
            if "```json" in text.lower():
                # Extract JSON from ```json ... ``` block
                parts = text.split("```json")
                if len(parts) > 1:
                    text = parts[1].split("```")[0].strip()
            elif "```" in text:
                # Extract from generic code block
                parts = text.split("```")
                if len(parts) > 1:
                    text = parts[1].split("```")[0].strip()
            
            # Try to find JSON object in the text - use a more robust pattern that handles nested structures
            import re
            # Try to find the JSON object, handling nested braces and escaped quotes
            # First, try to find complete JSON object
            brace_count = 0
            json_start = text.find('{')
            if json_start != -1:
                json_text = text[json_start:]
                # Find matching closing brace
                for i, char in enumerate(json_text):
                    if char == '{':
                        brace_count += 1
                    elif char == '}':
                        brace_count -= 1
                        if brace_count == 0:
                            text = json_text[:i+1]
                            break
            
            # Parse JSON - handle potential parsing errors
            try:
                explanation = json.loads(text)
            except json.JSONDecodeError:
                # If parsing fails, try to extract fields manually (handled in except block below)
                raise
            
            # Ensure all required fields and extract corrected_code properly
            corrected_code = explanation.get("corrected_code")
            
            # Handle null or empty corrected_code
            if not corrected_code or corrected_code == "null" or corrected_code.lower() == "none":
                # Try to generate corrected code from the original code and errors
                logger.warning("LLM returned null/empty corrected_code, attempting to extract from fix field")
                fix_text = explanation.get("fix", "")
                # If fix contains code blocks, extract them
                if "```" in fix_text:
                    import re
                    code_blocks = re.findall(r'```(?:c|java|C|JAVA)?\n?(.*?)```', fix_text, re.DOTALL)
                    if code_blocks:
                        corrected_code = code_blocks[-1].strip()
                # If still no code, don't use original as fallback - return None so frontend can handle
                if not corrected_code or corrected_code == "null":
                    corrected_code = None
            
            if corrected_code and isinstance(corrected_code, str):
                # Remove code block markers if present
                corrected_code = corrected_code.strip()
                if corrected_code.startswith("```"):
                    corrected_code = corrected_code.split("```")[1]
                    if "\n" in corrected_code:
                        corrected_code = corrected_code.split("\n", 1)[1]
                    corrected_code = corrected_code.rsplit("```", 1)[0].strip()
                # Unescape JSON string escapes
                corrected_code = corrected_code.replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')
                
                # Note: Validation that corrected_code differs from original is done in analyzer.py
                # where we have access to both the original code and the LLM response
            
            # Clean up the cause field - remove JSON artifacts and format properly
            cause = explanation.get("cause", "No cause analysis provided")
            
            # Ensure cause is a string
            if not isinstance(cause, str):
                if isinstance(cause, (dict, list)):
                    try:
                        cause = json.dumps(cause, indent=2)
                    except:
                        cause = str(cause)
                else:
                    cause = str(cause)
            
            if isinstance(cause, str):
                # Remove JSON formatting artifacts
                cause = cause.strip()
                # Remove markdown code blocks if present
                if "```" in cause:
                    # Remove all code blocks
                    cause = re.sub(r'```json\s*', '', cause, flags=re.IGNORECASE)
                    cause = re.sub(r'```\s*', '', cause)
                # Remove JSON structure artifacts (opening/closing braces, brackets)
                cause = re.sub(r'^\s*\{[\s\n]*', '', cause)
                cause = re.sub(r'[\s\n]*\}\s*$', '', cause)
                cause = re.sub(r'^\s*\[[\s\n]*', '', cause)
                cause = re.sub(r'[\s\n]*\]\s*$', '', cause)
                # Remove JSON field markers if they appear in the text
                cause = re.sub(r'^\s*"cause"\s*:\s*', '', cause, flags=re.IGNORECASE)
                cause = re.sub(r'^\s*"summary"\s*:\s*', '', cause, flags=re.IGNORECASE)
                # Remove trailing commas and standalone JSON punctuation
                cause = re.sub(r',\s*$', '', cause)
                # Remove lines that are just JSON punctuation
                lines = cause.split('\n')
                cleaned_lines = []
                for line in lines:
                    trimmed = line.strip()
                    # Skip lines that are just JSON artifacts
                    if trimmed and trimmed not in [',', ']', '}', '[', '{', '},', '],']:
                        cleaned_lines.append(line)
                cause = '\n'.join(cleaned_lines)
                # Unescape JSON string escapes
                cause = cause.replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')
                cause = cause.strip()
            
            # Construct cause string from all_errors if available
            all_errors = explanation.get("all_errors", [])
            if isinstance(all_errors, list) and len(all_errors) > 0:
                new_cause = ""
                # Sort errors by line number
                try:
                    all_errors.sort(key=lambda x: int(x.get("line", 0)) if isinstance(x, dict) else 0)
                except:
                    pass
                
                for err in all_errors:
                    if isinstance(err, dict):
                        line = err.get("line", "?")
                        msg = err.get("message", "Error")
                        exp = err.get("explanation", "")
                        
                        # Format: • Line X: [Message] - [Explanation]
                        if exp:
                            new_cause += f"• Line {line}: {msg} - {exp}\n"
                        else:
                            new_cause += f"• Line {line}: {msg}\n"
                
                if new_cause:
                    cause = new_cause.strip()

            return {
                "summary": explanation.get("summary", "No summary provided"),
                "cause": cause,
                "fix": explanation.get("fix", "No fix suggestions provided"),
                "corrected_code": corrected_code,
                "additional_errors": explanation.get("additional_errors", [])
            }
            
        except json.JSONDecodeError as e:
            # If JSON parsing fails, try to extract information manually
            logger.warning(f"Failed to parse LLM response as JSON: {e}")
            logger.debug(f"Response text: {response_text[:500]}")
            
            import re
            
            # Try to extract fields from the text even if not valid JSON
            summary = None
            cause = None
            fix = None
            corrected_code = None
            
            # Try to find JSON-like structure in the text
            # Look for "summary": "..." or "cause": "..." patterns
            summary_match = re.search(r'"summary"\s*:\s*"([^"]*(?:\\.[^"]*)*)"', response_text, re.IGNORECASE | re.DOTALL)
            if summary_match:
                summary = summary_match.group(1).replace('\\n', '\n').replace('\\"', '"')
            
            # Try to extract cause field - handle long multi-line content
            # Pattern 1: Standard JSON string (handles escaped quotes and newlines)
            cause_match = re.search(r'"cause"\s*:\s*"((?:[^"\\]|\\.|\\n)*)"', response_text, re.IGNORECASE | re.DOTALL)
            if not cause_match:
                # Pattern 2: Multi-line cause that might span multiple lines
                # Look for "cause": followed by content until next field or end of object
                cause_match = re.search(r'"cause"\s*:\s*"((?:[^"]|\\"|\\n)*)"', response_text, re.IGNORECASE | re.DOTALL)
            if not cause_match:
                # Pattern 3: Try to find cause field even if JSON is malformed
                # Look for content between "cause": and next field or closing brace
                cause_match = re.search(r'"cause"\s*:\s*"([^"]*(?:\\.[^"]*)*)"', response_text, re.IGNORECASE | re.DOTALL)
            if cause_match:
                cause = cause_match.group(1).replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')
                # Clean up any remaining escape sequences
                cause = cause.replace('\\t', '\t').replace('\\r', '\r')
            
            fix_match = re.search(r'"fix"\s*:\s*"([^"]*(?:\\.[^"]*)*)"', response_text, re.IGNORECASE | re.DOTALL)
            if not fix_match:
                # Try multiline fix
                fix_match = re.search(r'"fix"\s*:\s*"((?:[^"\\]|\\.|\\n)*)"', response_text, re.IGNORECASE | re.DOTALL)
            if fix_match:
                fix = fix_match.group(1).replace('\\n', '\n').replace('\\"', '"')
            
            # Try to find corrected_code field - handle both JSON string format and code blocks
            # First try JSON format
            corrected_code_match = re.search(r'"corrected_code"\s*:\s*"((?:[^"\\]|\\.|\\n)*)"', response_text, re.IGNORECASE | re.DOTALL)
            if corrected_code_match:
                corrected_code = corrected_code_match.group(1).replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')
            
            # If not found in JSON, try to find code blocks in the response
            if not corrected_code or corrected_code.lower() in ['null', 'none', '']:
                code_blocks = re.findall(r'```(?:c|java|C|JAVA)?\n?(.*?)```', response_text, re.DOTALL)
                if code_blocks:
                    # Use the last/largest code block as corrected code
                    corrected_code = max(code_blocks, key=len).strip()
            
            # If still no corrected_code found, try to extract from fix field if it contains code
            if (not corrected_code or corrected_code.lower() in ['null', 'none', '']) and fix:
                fix_code_blocks = re.findall(r'```(?:c|java|C|JAVA)?\n?(.*?)```', fix, re.DOTALL)
                if fix_code_blocks:
                    corrected_code = max(fix_code_blocks, key=len).strip()
                elif fix and (fix.count('\n') > 5 or '#include' in fix or 'public class' in fix or 'class ' in fix):
                    # Fix text itself might be code
                    corrected_code = fix.strip()
            
            # If we still don't have cause, try to extract from the response text directly
            if not cause:
                # Look for explanation-like text after "cause" or "explanation" keywords
                # Try to find a larger section that might contain the full explanation
                cause_section = re.search(r'(?:cause|explanation)[\s:]*["\']?([^"\']{50,2000})', response_text, re.IGNORECASE | re.DOTALL)
                if cause_section:
                    cause = cause_section.group(1).strip()
                else:
                    # Use a larger portion of the response as cause - don't limit to 10 lines
                    lines = response_text.split('\n')
                    # Skip lines that look like JSON structure
                    meaningful_lines = [l for l in lines if l.strip() and not l.strip().startswith('{') and not l.strip().startswith('}') and not l.strip().startswith('"') and not l.strip().startswith('```')]
                    if meaningful_lines:
                        # Take all meaningful lines, not just first 10
                        cause = '\n'.join(meaningful_lines)
            
            # Fallback values
            if not summary:
                summary = response_text[:200] if response_text else "Explanation generated"
            if not cause:
                # Try to use the full response as cause - don't truncate
                # Remove JSON structure markers first
                cleaned_response = response_text
                cleaned_response = re.sub(r'```json\s*', '', cleaned_response, flags=re.IGNORECASE)
                cleaned_response = re.sub(r'```\s*', '', cleaned_response)
                cleaned_response = re.sub(r'^\s*\{[\s\n]*', '', cleaned_response)
                cleaned_response = re.sub(r'[\s\n]*\}\s*$', '', cleaned_response)
                cause = cleaned_response.strip()
            if not fix:
                fix = "Please review the error messages and code carefully"
            
            # Try to find corrected code in code blocks
            code_blocks = re.findall(r'```(?:c|java)?\n?(.*?)```', response_text, re.DOTALL)
            if code_blocks and not corrected_code:
                corrected_code = code_blocks[-1].strip()
            
            return {
                "summary": summary,
                "cause": cause,
                "fix": fix,
                "corrected_code": corrected_code
            }
        except Exception as e:
            logger.error(f"Error parsing LLM response: {e}", exc_info=True)
            return {
                "summary": response_text[:200] if response_text else "Explanation generated",
                "cause": "Error parsing LLM response",
                "fix": "Please review the error messages and code carefully",
                "corrected_code": None
            }

