package billingexpr

import (
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func TestTaskUsageExpressionUsesFactsAndTaskQuotaConversion(t *testing.T) {
	expression := `tier("1080p", u("seconds") * (u("resolution") == "1080p" ? 0.4 : 0.2))`
	cost, trace, err := RunExprWithRequest(expression, TokenParams{}, RequestInput{Usage: map[string]any{"seconds": 10.0, "resolution": "1080p"}})
	require.NoError(t, err)
	assert.Equal(t, 4.0, cost)
	assert.Equal(t, "1080p", trace.MatchedTier)
	result, err := ComputeTieredQuotaWithRequest(&BillingSnapshot{ExprString: expression, ExprHash: ExprHashString(expression), GroupRatio: 2, QuotaPerUnit: 500000, ExprVersion: 1, TaskUsageBilling: true}, TokenParams{}, RequestInput{Usage: map[string]any{"seconds": 10.0, "resolution": "1080p"}})
	require.NoError(t, err)
	assert.Equal(t, 4_000_000, result.ActualQuotaAfterGroup)
}

func TestLeoReferenceDurationAndFixedTaskFeeUseFrozenTaskExpression(t *testing.T) {
	expression := `u("resolution") == "1080p" ? tier("1080p", 0.1 + u("seconds") * 0.8 + u("input_video_seconds") * 0.8) : tier("720p", 0.1 + u("seconds") * 0.4 + u("input_video_seconds") * 0.4)`
	snapshot := &BillingSnapshot{ExprString: expression, ExprHash: ExprHashString(expression), GroupRatio: 2, QuotaPerUnit: 500000, ExprVersion: 1, TaskUsageBilling: true}
	for _, reference := range []float64{0, 1, 8, 30} {
		usage := map[string]any{"seconds": 5.0, "input_video_seconds": reference, "resolution": "720p"}
		result, err := ComputeTieredQuotaWithRequest(snapshot, TokenParams{}, RequestInput{Usage: usage})
		require.NoError(t, err)
		// The fixed task fee appears once, and the host applies the group ratio once.
		assert.InDelta(t, (0.1+5*0.4+reference*0.4)*1_000_000, result.ActualQuotaAfterGroup, 1)
	}
}
