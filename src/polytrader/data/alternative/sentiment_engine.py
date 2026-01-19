"""
Sentiment Engine for Polymarket Alternative Data.

Adapted from Investment Project's localSentiment.js
Uses transformer models (DistilBERT) + financial lexicon adjustments.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class SentimentResult:
    """Result of sentiment analysis."""
    
    score: float  # -1 (negative) to 1 (positive)
    label: str  # 'positive', 'negative', 'neutral'
    confidence: float  # 0 to 1
    lexicon_adjustment: float  # Adjustment from financial lexicon
    emoji_score: float  # Sentiment from emojis


class PolymarketFinancialLexicon:
    """
    Financial lexicon for prediction markets.
    
    Adapted from Investment Project's financial lexicon with
    Polymarket-specific terms.
    """
    
    def __init__(self):
        # Strong bullish signals
        self.strong_bullish = [
            'moon', 'mooning', 'rocket', 'rockets', 'tendies', 'diamond hands', 'diamondhands',
            'bullish', 'bull', 'calls', 'long', 'buy the dip', 'btd', 'undervalued',
            'beat expectations', 'beats', 'exceeded', 'upgrade', 'upgraded', 'outperform',
            'strong buy', 'accumulate', 'breakout', 'rally', 'squeeze',
            'massive upside', 'explosive growth', 'printing money',
            # Polymarket-specific
            'resolved yes', 'will happen', 'likely yes', 'high probability', 'odds increasing',
            'smart money buying', 'whales accumulating', 'great odds', 'underpriced',
        ]
        
        # Moderate bullish signals
        self.bullish = [
            'buy', 'buying', 'bought', 'hold', 'holding', 'hodl', 'gains', 'gain',
            'profit', 'profits', 'winner', 'winning', 'green', 'up', 'rising',
            'growth', 'growing', 'positive', 'optimistic', 'confident', 'support',
            'rebound', 'recovery', 'recovering', 'opportunity', 'upside', 'potential',
            # Polymarket-specific
            'likely', 'probable', 'expect yes', 'leaning yes', 'good odds',
            'value bet', 'edge here', 'mispriced', 'market wrong',
        ]
        
        # Strong bearish signals
        self.strong_bearish = [
            'crash', 'crashing', 'dump', 'dumping', 'tank', 'tanking', 'collapse',
            'puts', 'short', 'shorting', 'overvalued', 'bubble', 'scam', 'fraud',
            'miss expectations', 'missed', 'downgrade', 'downgraded', 'underperform',
            'sell off', 'selloff', 'bagholding', 'bagholder', 'rekt',
            'bankruptcy', 'bankrupt', 'delisted', 'worthless',
            # Polymarket-specific
            'resolved no', 'wont happen', 'unlikely', 'low probability', 'odds dropping',
            'overpriced', 'avoid', 'trap', 'sucker bet',
        ]
        
        # Moderate bearish signals
        self.bearish = [
            'sell', 'selling', 'sold', 'drop', 'dropping', 'fall', 'falling',
            'loss', 'losses', 'losing', 'loser', 'red', 'down', 'declining',
            'decline', 'negative', 'pessimistic', 'worried', 'concern', 'risk',
            'risky', 'overpriced', 'expensive', 'resistance', 'pullback', 'correction',
            # Polymarket-specific
            'leaning no', 'expect no', 'doubt it', 'skeptical', 'uncertain',
            'poor odds', 'bad value', 'stay away',
        ]
        
        # Neutral/informational
        self.neutral = [
            'dd', 'due diligence', 'analysis', 'research', 'question', 'thoughts',
            'opinion', 'imo', 'imho', 'what do you think', 'discussion', 'news',
            # Polymarket-specific
            'watching', 'monitoring', 'waiting', 'undecided', 'coin flip',
            'need more info', 'unclear', 'toss up',
        ]
        
        # Compile regex patterns for performance
        self.patterns = {
            'strong_bullish': self._compile_pattern(self.strong_bullish),
            'bullish': self._compile_pattern(self.bullish),
            'strong_bearish': self._compile_pattern(self.strong_bearish),
            'bearish': self._compile_pattern(self.bearish),
            'neutral': self._compile_pattern(self.neutral),
        }
        
        # Emoji patterns
        self.emoji_patterns = {
            'rockets': re.compile(r'🚀'),
            'charts_up': re.compile(r'📈'),
            'fire': re.compile(r'🔥'),
            'money': re.compile(r'💰|💵|💸'),
            'warning': re.compile(r'⚠️|🚨'),
            'charts_down': re.compile(r'📉'),
            'thumbs_up': re.compile(r'👍'),
            'thumbs_down': re.compile(r'👎'),
            'check': re.compile(r'✅'),
            'cross': re.compile(r'❌'),
        }
    
    def _compile_pattern(self, words: list[str]) -> re.Pattern:
        """Compile a regex pattern from list of words."""
        # Escape special characters and create word boundary pattern
        escaped = [re.escape(word) for word in words]
        pattern = r'\b(' + '|'.join(escaped) + r')\b'
        return re.compile(pattern, re.IGNORECASE)
    
    def analyze_text(self, text: str) -> float:
        """
        Analyze text using financial lexicon.
        
        Returns:
            Sentiment adjustment score from -1 to 1
        """
        if not text:
            return 0.0
        
        text_lower = text.lower()
        
        # Count matches for each category
        strong_bullish_count = len(self.patterns['strong_bullish'].findall(text_lower))
        bullish_count = len(self.patterns['bullish'].findall(text_lower))
        strong_bearish_count = len(self.patterns['strong_bearish'].findall(text_lower))
        bearish_count = len(self.patterns['bearish'].findall(text_lower))
        neutral_count = len(self.patterns['neutral'].findall(text_lower))
        
        # Calculate weighted score
        score = 0.0
        score += strong_bullish_count * 0.8
        score += bullish_count * 0.4
        score -= strong_bearish_count * 0.8
        score -= bearish_count * 0.4
        
        # Reduce confidence if neutral language present
        if neutral_count > 0:
            score *= 0.7
        
        # Normalize to -1 to 1 range
        # Max expected matches per text: ~10
        score = max(-1.0, min(1.0, score / 5.0))
        
        return score
    
    def analyze_emojis(self, text: str) -> float:
        """
        Analyze emoji sentiment.
        
        Returns:
            Emoji sentiment score from -1 to 1
        """
        if not text:
            return 0.0
        
        score = 0.0
        
        # Positive emojis
        score += len(self.emoji_patterns['rockets'].findall(text)) * 0.3
        score += len(self.emoji_patterns['charts_up'].findall(text)) * 0.2
        score += len(self.emoji_patterns['fire'].findall(text)) * 0.15
        score += len(self.emoji_patterns['money'].findall(text)) * 0.2
        score += len(self.emoji_patterns['thumbs_up'].findall(text)) * 0.1
        score += len(self.emoji_patterns['check'].findall(text)) * 0.1
        
        # Negative emojis
        score -= len(self.emoji_patterns['warning'].findall(text)) * 0.2
        score -= len(self.emoji_patterns['charts_down'].findall(text)) * 0.2
        score -= len(self.emoji_patterns['thumbs_down'].findall(text)) * 0.1
        score -= len(self.emoji_patterns['cross'].findall(text)) * 0.1
        
        # Normalize
        score = max(-1.0, min(1.0, score))
        
        return score


class SentimentEngine:
    """
    Sentiment analysis engine using transformer models + financial lexicon.
    
    Adapted from Investment Project's localSentiment.js
    Uses DistilBERT for base sentiment + financial lexicon adjustments.
    """
    
    def __init__(
        self,
        model_name: str = "distilbert-base-uncased-finetuned-sst-2-english",
        use_gpu: bool = False,
    ):
        """
        Initialize sentiment engine.
        
        Args:
            model_name: HuggingFace model name for sentiment analysis
            use_gpu: Whether to use GPU acceleration
        """
        self.model_name = model_name
        self.use_gpu = use_gpu
        self.lexicon = PolymarketFinancialLexicon()
        
        # Lazy load transformers (expensive import)
        self._model = None
        self._tokenizer = None
        self._pipeline = None
        
        logger.info("sentiment_engine_initialized", model=model_name)
    
    def _load_model(self):
        """Lazy load the transformer model."""
        if self._pipeline is not None:
            return
        
        try:
            from transformers import pipeline
            
            logger.info("loading_sentiment_model", model=self.model_name)
            
            device = 0 if self.use_gpu else -1
            self._pipeline = pipeline(
                "sentiment-analysis",
                model=self.model_name,
                device=device,
            )
            
            logger.info("sentiment_model_loaded", model=self.model_name)
        except ImportError:
            logger.error("transformers_not_installed")
            raise ImportError(
                "transformers library not installed. "
                "Install with: pip install transformers torch"
            )
        except Exception as e:
            logger.error("sentiment_model_load_failed", error=str(e))
            raise
    
    def analyze_text(
        self,
        text: str,
        use_lexicon: bool = True,
        use_emojis: bool = True,
    ) -> SentimentResult:
        """
        Analyze sentiment of text.
        
        Args:
            text: Text to analyze
            use_lexicon: Whether to apply financial lexicon adjustments
            use_emojis: Whether to include emoji sentiment
        
        Returns:
            SentimentResult with score, label, and confidence
        """
        if not text or not text.strip():
            return SentimentResult(
                score=0.0,
                label='neutral',
                confidence=0.0,
                lexicon_adjustment=0.0,
                emoji_score=0.0,
            )
        
        # Load model if not already loaded
        self._load_model()
        
        # Get base sentiment from transformer
        try:
            # Truncate text to model max length (512 tokens for DistilBERT)
            truncated_text = text[:2000]  # Roughly 512 tokens
            
            result = self._pipeline(truncated_text)[0]
            
            # Convert to -1 to 1 scale
            base_score = result['score'] if result['label'] == 'POSITIVE' else -result['score']
            base_confidence = result['score']
            
        except Exception as e:
            logger.warning("sentiment_analysis_failed", error=str(e))
            # Fallback to lexicon-only
            base_score = 0.0
            base_confidence = 0.0
        
        # Apply lexicon adjustment
        lexicon_adjustment = 0.0
        if use_lexicon:
            lexicon_adjustment = self.lexicon.analyze_text(text)
        
        # Apply emoji sentiment
        emoji_score = 0.0
        if use_emojis:
            emoji_score = self.lexicon.analyze_emojis(text)
        
        # Combine scores with weights
        # 60% transformer, 25% lexicon, 15% emojis
        final_score = (
            base_score * 0.60 +
            lexicon_adjustment * 0.25 +
            emoji_score * 0.15
        )
        
        # Clamp to -1 to 1
        final_score = max(-1.0, min(1.0, final_score))
        
        # Determine label
        if final_score > 0.1:
            label = 'positive'
        elif final_score < -0.1:
            label = 'negative'
        else:
            label = 'neutral'
        
        # Calculate confidence
        # High confidence if all signals agree
        signals_agree = (
            (base_score > 0 and lexicon_adjustment > 0 and emoji_score >= 0) or
            (base_score < 0 and lexicon_adjustment < 0 and emoji_score <= 0)
        )
        
        confidence = base_confidence
        if signals_agree:
            confidence = min(1.0, confidence * 1.2)
        else:
            confidence = confidence * 0.8
        
        return SentimentResult(
            score=final_score,
            label=label,
            confidence=confidence,
            lexicon_adjustment=lexicon_adjustment,
            emoji_score=emoji_score,
        )
    
    def analyze_batch(
        self,
        texts: list[str],
        use_lexicon: bool = True,
        use_emojis: bool = True,
    ) -> list[SentimentResult]:
        """
        Analyze sentiment for multiple texts (more efficient).
        
        Args:
            texts: List of texts to analyze
            use_lexicon: Whether to apply financial lexicon adjustments
            use_emojis: Whether to include emoji sentiment
        
        Returns:
            List of SentimentResult objects
        """
        # For now, just process individually
        # TODO: Implement true batch processing with transformer
        return [
            self.analyze_text(text, use_lexicon, use_emojis)
            for text in texts
        ]
