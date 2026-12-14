package controller

import (
	"encoding/json"
	"net/http"
	"slices"
	"strconv"
	"strings"

	"github.com/QuantumNous/new-api/common"
	"github.com/QuantumNous/new-api/constant"
	"github.com/QuantumNous/new-api/model"
	"github.com/QuantumNous/new-api/service"
	"github.com/gin-gonic/gin"
)

// Public catalog prices are imported in USD. Only live channel capabilities
// can make a catalog entry callable. The catalog never grants relay access.
type catalogModel struct {
	model.Pricing
	GroupModelPrice    map[string]float64         `json:"group_model_price,omitempty"`
	GroupPricingRule   map[string]json.RawMessage `json:"group_pricing_rule,omitempty"`
	Available          bool                       `json:"available"`
	AvailableGroups    []string                   `json:"available_groups"`
	AvailableEndpoints []constant.EndpointType    `json:"available_endpoint_types"`
}

type publicCatalog struct {
	Data      []catalogModel        `json:"data"`
	Vendors   []model.PricingVendor `json:"vendors"`
	Endpoints map[string]struct {
		Method string `json:"method"`
		Path   string `json:"path"`
	} `json:"supported_endpoint"`
	Version string `json:"pricing_version"`
}

type catalogTranslation struct {
	Descriptions map[string]string              `json:"descriptions"`
	Tags         map[string]string              `json:"tags"`
	Groups       map[string]string              `json:"groups"`
	Vendors      map[string]model.PricingVendor `json:"vendors"`
}

func catalogLanguage(lang string) string {
	lang = strings.ToLower(strings.ReplaceAll(lang, "_", "-"))
	switch lang {
	case "zh-tw", "zh-hant", "zh-hk", "zhtw":
		return "zh-TW"
	case "zhcn":
		return "zh"
	}
	base, _, _ := strings.Cut(lang, "-")
	switch base {
	case "zh", "fr", "ru", "ja", "vi":
		return base
	}
	return "en"
}

func servePublicCatalog(c *gin.Context, active []model.Pricing, groups map[string]string, ratios map[string]float64, auto []string) bool {
	lang := catalogLanguage(c.Query("lang"))
	common.OptionMapRWMutex.RLock()
	raw := common.OptionMap["IAPIPublicCatalog"]
	localized := common.OptionMap["IAPICatalogLocale_"+lang]
	common.OptionMapRWMutex.RUnlock()
	if raw == "" {
		return false
	}
	var catalog publicCatalog
	if common.UnmarshalJsonStr(raw, &catalog) != nil || len(catalog.Data) == 0 {
		c.AbortWithStatus(http.StatusServiceUnavailable)
		return true
	}
	var translation catalogTranslation
	if localized != "" && common.UnmarshalJsonStr(localized, &translation) != nil {
		translation = catalogTranslation{}
		lang = "en"
	}
	for group := range groups {
		if label := translation.Groups[group]; label != "" {
			groups[group] = label
		}
	}
	for i, v := range catalog.Vendors {
		translated := translation.Vendors[strconv.Itoa(v.ID)]
		if translated.Name != "" {
			catalog.Vendors[i].Name = translated.Name
		}
		if translated.Description != "" {
			catalog.Vendors[i].Description = translated.Description
		}
	}
	routes := make(map[string]model.Pricing, len(active))
	for _, route := range active {
		routes[route.ModelName] = route
	}
	listed := make([]catalogModel, 0, len(catalog.Data))
	prices := make([]model.Pricing, 0, len(catalog.Data))
	for _, item := range catalog.Data {
		route := routes[item.ModelName]
		item.AvailableGroups = []string{}
		item.AvailableEndpoints = []constant.EndpointType{}
		item.EnableGroup = slices.DeleteFunc(item.EnableGroup, func(g string) bool { _, ok := groups[g]; return !ok })
		if len(item.EnableGroup) == 0 {
			continue
		}
		for g := range item.GroupModelPrice {
			if _, ok := groups[g]; !ok {
				delete(item.GroupModelPrice, g)
			}
		}
		for g := range item.GroupPricingRule {
			if _, ok := groups[g]; !ok {
				delete(item.GroupPricingRule, g)
			}
		}
		for _, g := range item.EnableGroup {
			if slices.Contains(route.EnableGroup, g) || slices.Contains(route.EnableGroup, "all") {
				item.AvailableGroups = append(item.AvailableGroups, g)
			}
		}
		for _, ep := range item.SupportedEndpointTypes {
			if len(item.AvailableGroups) > 0 && slices.Contains(route.SupportedEndpointTypes, ep) {
				item.AvailableEndpoints = append(item.AvailableEndpoints, ep)
			}
		}
		item.Available = len(item.AvailableEndpoints) > 0
		if desc := translation.Descriptions[item.ModelName]; desc != "" {
			item.Description = desc
		}
		if tag := translation.Tags[item.Tags]; tag != "" {
			item.Tags = tag
		}
		listed = append(listed, item)
		prices = append(prices, item.Pricing)
	}
	c.Header("Content-Language", lang)
	c.Header("Cache-Control", "private, no-store")
	c.JSON(http.StatusOK, gin.H{
		"success": true, "data": listed, "vendors": catalog.Vendors, "group_ratio": ratios,
		"usable_group": groups, "supported_endpoint": catalog.Endpoints, "auto_groups": auto,
		"model_order": service.BuildModelSquareOrder(prices), "pricing_version": catalog.Version,
	})
	return true
}
