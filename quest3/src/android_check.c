#include "../../image/src/layer/q2vrdisplay.c"
extern int printf(const char *, ...);
extern void exit(int);
extern int unsetenv(const char *);
#define CHECK(x) do { if (!(x)) { printf("FAILED line %d: %s\n", __LINE__, #x); exit(1); } } while (0)

static int lists, formats, outside_seen;
static VkResult create(VkDevice device, const VkImageCreateInfo *info, const void *allocator, VkImage *image)
{
	lists = formats = outside_seen = 0;
	for (const VkBaseInStructure *p = info->pNext; p; p = p->pNext) {
		if (p->sType == VK_STRUCTURE_TYPE_EXTERNAL_MEMORY_IMAGE_CREATE_INFO) outside_seen++;
		if (p->sType != VK_STRUCTURE_TYPE_IMAGE_FORMAT_LIST_CREATE_INFO) continue;
		const VkImageFormatListCreateInfo *list = (const void *)p;
		lists++;
		for (unsigned i = 0; i < list->viewFormatCount; i++) formats |= list->pViewFormats[i] == info->format;
	}
	*image = (VkImage)1;
	return VK_SUCCESS;
}
static void needs(VkDevice device, VkImage image, VkMemoryRequirements *out) { out->size = 18571264; out->alignment = 4096; out->memoryTypeBits = 7; }

static struct dev *d = &devs[0];
static int key;
static void *handle = &key;

static int listed(VkFormat format, uint32_t flags, uint32_t width, uint32_t handles, int own)
{
	VkImageFormatListCreateInfo list = { VK_STRUCTURE_TYPE_IMAGE_FORMAT_LIST_CREATE_INFO, 0, 1, &format };
	VkExternalMemoryImageCreateInfo outside = { VK_STRUCTURE_TYPE_EXTERNAL_MEMORY_IMAGE_CREATE_INFO, own ? &list : 0, handles };
	VkImageCreateInfo info = { VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, &outside, flags, VK_IMAGE_TYPE_2D, format, { width, 1556, 1 }, 1, 2, VK_SAMPLE_COUNT_1_BIT, VK_IMAGE_TILING_OPTIMAL, 0x17 };
	VkImage image;
	CHECK(q_CreateImage((VkDevice)&handle, &info, 0, &image) == VK_SUCCESS);
	CHECK(outside_seen == 1);
	CHECK(!lists || formats);
	return lists;
}

int main(void)
{
	unsetenv("SteamGameId");
	setenv("Q2VR_EXTLINEAR", "0", 1);
	setenv("Q2VR_QUEST3", "1", 1);
	d->key = handle; d->dev = (VkDevice)&handle;
	d->CreateImage = (void *)create; d->GetImageMemoryRequirements = (void *)needs;
	CHECK(dev_of(&handle) == d);
	unlink(ANDROID_APP);
	CHECK(listed(VK_FORMAT_R8G8B8A8_SRGB, 0x108, 1440, 1, 0) == 0);
	close(open(ANDROID_APP, 01 | 0100, 0644));
	CHECK(listed(VK_FORMAT_R8G8B8A8_SRGB, 0x108, 1440, 1, 0) == 1);
	CHECK(listed(VK_FORMAT_R8G8B8A8_UNORM, 0x8, 1440, 1, 0) == 1);
	CHECK(listed(VK_FORMAT_B8G8R8A8_SRGB, 0x108, 1440, 1, 0) == 1);
	CHECK(listed(VK_FORMAT_R8G8B8A8_SRGB, 0, 1440, 1, 0) == 0);
	CHECK(listed(VK_FORMAT_R8G8B8A8_SRGB, 0x108, 1440, 0x200, 0) == 0);
	CHECK(listed(VK_FORMAT_R8G8B8A8_SRGB, 0x108, 64, 1, 0) == 0);
	CHECK(listed(VK_FORMAT_R8G8B8A8_SRGB, 0x108, 1440, 1, 1) == 1);
	CHECK(listed(VK_FORMAT_D24_UNORM_S8_UINT, 0x8, 1440, 1, 0) == 0);
	unlink(ANDROID_APP);
	CHECK(listed(VK_FORMAT_R8G8B8A8_SRGB, 0x108, 1440, 1, 0) == 0);
	printf("pictures of Android apps: OK\n");
	return 0;
}
