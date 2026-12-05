package plugins_test

import (
	"os"
	"strings"
	"testing"

	"github.com/QuantumNous/new-api/common"
	"github.com/QuantumNous/new-api/pkg/jsplugin"
	builtinplugins "github.com/QuantumNous/new-api/plugins"
	"github.com/stretchr/testify/require"
)

func leoContracts(t *testing.T, kind string) (string, string) {
	t.Helper()
	name := "wan-3.0-dmj"
	if kind == "music" {
		name = "sd-music-1.0-preview-dmj"
	}
	if kind == "image" {
		name = "seedream-5.5-jkn"
	}
	rule := map[string]any{"mode": "per_second", "reference_mode": "same", "reference_max_seconds": "30", "min_seconds": "4", "max_seconds": "30", "default_seconds": "5", "expected_count": "1", "max_count": "2"}
	encoded, err := common.Marshal(map[string]any{name: map[string]any{"model": name, "kind": kind, "version": "frozen-v1", "default_resolution": "720p", "usage_resolutions": []string{"720p", "1080p"}, "resolutions": map[string]any{"720p": map[string]any{"rule": rule}}}})
	require.NoError(t, err)
	return name, string(encoded)
}

func TestLeoBillingPluginContracts(t *testing.T) {
	template, err := os.ReadFile("testdata/leo-task.js")
	require.NoError(t, err)
	for _, kind := range []string{"video", "image"} {
		t.Run(kind, func(t *testing.T) {
			name, catalog := leoContracts(t, kind)
			source := strings.Replace(string(template), "const PRODUCTS = {};", "const PRODUCTS = "+catalog+";", 1)
			plugin, err := jsplugin.NewRegistry().Register(source, jsplugin.Options{Key: "leo-task"})
			require.NoError(t, err)
			resolution := plugin.Meta.UsageProfiles[0].Schema["resolution"]
			require.Contains(t, resolution.Enum, "1080p")
			require.Contains(t, resolution.EnumLabels["1080p"]["en"], "historical tasks only")
			ctx := map[string]any{"model": name, "requestBody": map[string]any{"model": name, "prompt": "sea", "video_urls": []string{"https://example.com/ref.mp4"}, "input_video_seconds": 0}}
			value, err := plugin.Engine.Call(t.Context(), "extractUsage", ctx)
			require.NoError(t, err)
			encoded, err := common.Marshal(value)
			require.NoError(t, err)
			var facts map[string]any
			require.NoError(t, common.Unmarshal(encoded, &facts))
			if kind == "video" {
				require.Equal(t, float64(0), facts["input_video_seconds"])
			} else {
				require.Equal(t, float64(1), facts["image_count"])
			}
			ack, err := plugin.Engine.Call(t.Context(), "parseSubmitResponse", ctx, map[string]any{"status": 200, "body": map[string]any{"id": "gen_test"}})
			require.NoError(t, err)
			encoded, err = common.Marshal(ack)
			require.NoError(t, err)
			var submitted map[string]any
			require.NoError(t, common.Unmarshal(encoded, &submitted))
			query := map[string]any{"model": name, "taskId": "gen_test", "state": submitted["state"]}
			body := map[string]any{"id": "gen_test", "status": "succeeded", "billing_usage": map[string]any{"version": 1, "rule_version": "frozen-v1", "model": name, "resolution": "720p", "seconds": 5, "input_video_seconds": 8, "input_video_seconds_source": "upstream", "requests": 1, "image_count": 2}}
			_, err = plugin.Engine.Call(t.Context(), "extractUsageOnComplete", query, map[string]any{}, body)
			require.NoError(t, err)
			delete(body, "billing_usage")
			for i := range 3 {
				result, err := plugin.Engine.Call(t.Context(), "parseTaskResult", query, body)
				require.NoError(t, err)
				encoded, err = common.Marshal(result)
				require.NoError(t, err)
				var parsed map[string]any
				require.NoError(t, common.Unmarshal(encoded, &parsed))
				query["state"] = parsed["state"]
				if i == 2 {
					require.Equal(t, "FAILURE", parsed["status"])
				} else {
					require.Equal(t, "IN_PROGRESS", parsed["status"])
				}
			}
		})
	}
}

func TestLeoSunoProductPreservesModelAndOneSongReservation(t *testing.T) {
	source, err := builtinplugins.Source("sunoapi")
	require.NoError(t, err)
	name, catalog := leoContracts(t, "music")
	source = strings.Replace(source, "const LEO_PRODUCTS = {};", "const LEO_PRODUCTS = "+catalog+";", 1)
	plugin, err := jsplugin.NewRegistry().Register(source, jsplugin.Options{Key: "sunoapi"})
	require.NoError(t, err)
	body := map[string]any{"model": name, "prompt": "sea"}
	ctx := map[string]any{"model": name, "action": "MUSIC", "requestBody": body, "params": map[string]any{"action": "music"}, "body": map[string]any{"kind": "json", "value": body}}
	intent, err := plugin.Engine.CallPath(t.Context(), "native", []string{"decodeSubmit"}, ctx)
	require.NoError(t, err)
	encoded, err := common.Marshal(intent)
	require.NoError(t, err)
	require.Contains(t, string(encoded), name)
	facts, err := plugin.Engine.Call(t.Context(), "extractUsage", ctx)
	require.NoError(t, err)
	encoded, err = common.Marshal(facts)
	require.NoError(t, err)
	require.JSONEq(t, `{"clips":1,"requests":1}`, string(encoded))
}
