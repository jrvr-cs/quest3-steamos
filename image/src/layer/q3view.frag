#version 450

layout(set = 0, binding = 9) uniform texture2D screens;
layout(set = 0, binding = 25) uniform sampler smooth_sampler;
layout(location = 0) in vec2 place;
layout(location = 0) out vec4 colour;

layout(constant_id = 0) const float INNER = 0.923010;
layout(constant_id = 1) const float OUTER = 1.514040;
layout(constant_id = 2) const float UP = 1.062270;
layout(constant_id = 3) const float DOWN = 1.570910;
layout(constant_id = 4) const float SWAPPED = 0.0;
layout(constant_id = 5) const float CURVED = 1.0;

const vec2 PANEL = vec2(2064.0, 2208.0);
const float FOCAL = 0.0301937 / (0.0430344 / 2064.0), SHIFT = 147.0, SIN21 = 0.35836795, COS21 = 0.93358043, FAR = 3.2;
const float BACK[129] = float[129](
	0.000000, 0.024993, 0.049940, 0.074800, 0.099531, 0.124095, 0.148458, 0.172587, 0.196452, 0.220022, 0.243266, 0.266148,
	0.288628, 0.310660, 0.332211, 0.353293, 0.373887, 0.393979, 0.413555, 0.432605, 0.451123, 0.469138, 0.486653, 0.503650,
	0.520113, 0.536027, 0.551386, 0.566258, 0.580660, 0.594577, 0.607997, 0.620912, 0.633322, 0.645362, 0.657077, 0.668390,
	0.679237, 0.689576, 0.699385, 0.708662, 0.717574, 0.726182, 0.734461, 0.742395, 0.749978, 0.757210, 0.764099, 0.770657,
	0.776891, 0.782759, 0.788324, 0.793655, 0.798804, 0.803813, 0.808713, 0.813536, 0.818308, 0.823053, 0.827799, 0.832571,
	0.837398, 0.842220, 0.846998, 0.851737, 0.856443, 0.861123, 0.865781, 0.870424, 0.875057, 0.879687, 0.884319, 0.888961,
	0.893619, 0.898297, 0.902991, 0.907699, 0.912418, 0.917146, 0.921881, 0.926618, 0.931356, 0.936089, 0.940816, 0.945532,
	0.950235, 0.954964, 0.959723, 0.964501, 0.969288, 0.974073, 0.978843, 0.983586, 0.988290, 0.992943, 0.997533, 1.002055,
	1.006536, 1.010984, 1.015398, 1.019778, 1.024127, 1.028444, 1.032730, 1.036985, 1.041210, 1.045405, 1.049572, 1.053709,
	1.057819, 1.061901, 1.065955, 1.069983, 1.073985, 1.077960, 1.081910, 1.085835, 1.089735, 1.093611, 1.097462, 1.101290,
	1.105095, 1.108876, 1.112636, 1.116372, 1.120087, 1.123780, 1.127452, 1.131102, 1.134732);

void main()
{
	float right = place.x < 0.5 ? 0.0 : 1.0;
	vec2 eye = vec2((place.x - right * 0.5) * 2.0, place.y);
	vec2 seen = vec2(mix(-OUTER, -INNER, right) + eye.x * (INNER + OUTER), eye.y * (UP + DOWN) - UP);
	float far = length(seen), at = min(far / FAR, 1.0) * 128.0;
	int low = min(int(at), 127);
	vec2 near = seen * (far > 1e-5 ? mix(BACK[low], BACK[low + 1], at - float(low)) / far : 1.0) * FOCAL;
	near.x += mix(SHIFT, -SHIFT, right);
	float down = mix(SIN21, -SIN21, right);
	vec2 panel = vec2(-near.x * COS21 - near.y * down, near.x * down - near.y * COS21) / PANEL + 0.5;
	float half_of = abs(1.0 - right - SWAPPED);
	vec2 size = vec2(textureSize(sampler2D(screens, smooth_sampler), 0));
	vec2 edge = vec2(1.0, 0.5) / size;
	vec3 c = textureLod(sampler2D(screens, smooth_sampler), vec2((clamp(panel.x, edge.x, 1.0 - edge.x) + half_of) * 0.5, clamp(panel.y, edge.y, 1.0 - edge.y)), 0.0).rgb;
	if (CURVED > 0.5) c = mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), greaterThan(c, vec3(0.04045)));
	bool inside = all(greaterThanEqual(eye, vec2(0.0))) && all(lessThanEqual(eye, vec2(1.0))) && all(greaterThanEqual(panel, vec2(0.0))) && all(lessThanEqual(panel, vec2(1.0)));
	colour = vec4(inside ? c : vec3(0.0), 1.0);
}
