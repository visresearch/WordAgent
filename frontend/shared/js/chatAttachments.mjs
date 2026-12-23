const imageExtensions = {
  'image/png': ['png'],
  'image/jpeg': ['jpg', 'jpeg'],
  'image/jpg': ['jpg', 'jpeg'],
  'image/webp': ['webp'],
  'image/gif': ['gif'],
  'image/bmp': ['bmp']
};

const supportedImages = new Set(Object.values(imageExtensions).flat());
// Match ALLOWED_EXTENSIONS in backend/app/api/routes/files.py for both picker and paste.
const documentEmoji = {
  pdf: '📕',
  docx: '📄',
  txt: '📃',
  md: '📝',
  csv: '📊',
  yml: '⚙️',
  yaml: '⚙️',
  ymal: '⚙️'
};
const attachmentExtensions = [...supportedImages, ...Object.keys(documentEmoji)];
const attachmentAccept = attachmentExtensions.map(ext => '.' + ext).join(',');

function extension(name) {
  return /\.([^.]+)$/.exec(name || '')?.[1].toLowerCase();
}

function supportsAttachment(file) {
  return attachmentExtensions.includes(extension(file.name));
}

export function isImageAttachment(file) {
  return file.is_image === true || !!imageExtensions[file.content_type || file.type]
    || supportedImages.has(extension(file.filename || file.name));
}

// Some WebViews expose only items, others expose files as well. These lists
// describe the same paste, so consume just one representation of each file.
function clipboardFiles(clipboard) {
  let files = Array.from(clipboard?.files || []);
  if (!files.length) {
    files = Array.from(clipboard?.items || [])
      .filter(item => item.kind === 'file')
      .map(item => item.getAsFile())
      .filter(Boolean);
  }
  return files.map((file, index) => {
    const extensions = imageExtensions[file.type];
    if (!extensions || extensions.includes(extension(file.name))) return file;
    // The upload endpoint identifies formats by filename, including unnamed screenshots.
    const name = file.name || `clipboard-${Date.now()}-${index + 1}`;
    return new File([file], `${name}.${extensions[0]}`, { type: file.type, lastModified: file.lastModified });
  });
}

export const chatAttachmentInput = {
  data() {
    return { attachmentAccept };
  },
  methods: {
    attachmentEmoji(file) {
      if (isImageAttachment(file)) return '🖼️';
      return documentEmoji[extension(file.name)] || '📎';
    },
    handleFileChange(event) {
      this.attachFiles(Array.from(event.target.files || []));
      event.target.value = '';
    },
    handlePaste(event) {
      const files = clipboardFiles(event.clipboardData);
      if (!files.length) return;
      if (!event.clipboardData.getData('text/plain')) event.preventDefault();
      this.attachFiles(files);
    },
    attachFiles(files) {
      const valid = [];
      const unsupported = [];
      for (const file of files) {
        if (supportsAttachment(file)) valid.push(file);
        else unsupported.push(file.name || this.$t('chat.unnamedFile'));
      }
      if (valid.length) this.$emit('add-files', valid);
      if (unsupported.length) {
        alert(this.$t('chat.unsupportedFiles', {
          files: unsupported.join(', '),
          formats: attachmentExtensions.join(', ')
        }));
      }
    }
  }
};
